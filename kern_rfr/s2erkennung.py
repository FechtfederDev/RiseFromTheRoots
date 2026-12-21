"""S2 detection: finds an installation of The Settlers II (Gold Edition) via a hash list and extracts the sprites.

The hash list `s2hashes.json` contains only checksums and sizes of selected files, no original data. The sprites are
extracted from the archives of the local installation, by the built-in LST reader or optionally by `lstpacker`
(a Return to the Roots tool), and stored as `<name>.png` in the library folder `config.originale`. External tools run
without a shell. The installation is never modified."""
import fnmatch
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

from kern_rfr import texte

HASHLISTE = Path(__file__).with_name("s2hashes.json")
TRANSPARENT = (0xFF, 0x00, 0x8F)
PALETTE = "GFX/PALETTE/PAL5.BBM"
NAME = re.compile(r"^(?P<idx>[0-9A-Fa-fU+x]+?)(?:\.(?P<typ>rle|player|shadow))?\.nx(?P<nx>-?\d+)\.ny(?P<ny>-?\d+)\.bmp$")


def hashliste() -> dict:
    return json.loads(HASHLISTE.read_text(encoding="utf-8"))["editionen"]


def _finde(wurzel: Path, rel: str) -> Path | None:
    """Find a file case-insensitively (DOS installation copied to Linux)."""
    p = wurzel
    for teil in rel.split("/"):
        if not p.is_dir():
            return None
        treffer = [c for c in p.iterdir() if c.name.lower() == teil.lower()]
        if not treffer:
            return None
        p = treffer[0]
    return p if p.is_file() else None


def _ist_ordner(p: Path) -> bool:
    try:
        return p.is_dir()
    except OSError:
        return False


def _inhalt(p: Path) -> list[Path]:
    """Contents of a folder, empty without read permission (players often pass a folder higher up)."""
    try:
        return sorted(p.iterdir())
    except OSError:
        return []


def wurzel_finden(pfad: str | Path) -> Path | None:
    """The folder containing DATA and GFX: the path itself, a subfolder `S2` or a folder one level below."""
    p = Path(pfad).expanduser()
    if not p.is_dir():
        return None
    for k in [p, *(c for c in _inhalt(p) if _ist_ordner(c))]:
        namen = {c.name.lower() for c in _inhalt(k)}
        if {"data", "gfx"} <= namen:
            return k
        if "s2" in namen:
            sub = next(c for c in _inhalt(k) if c.name.lower() == "s2")
            if _ist_ordner(sub) and {"data", "gfx"} <= {c.name.lower() for c in _inhalt(sub)}:
                return sub
    return None


def sha256_datei(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def erkennen(pfad: str | Path, liste: dict | None = None) -> dict:
    """{status, pfad, edition, name, treffer, von, fehlend, abweichend}. status: `erkannt` (all hashes of an edition
    match), `teilweise` (some), `unbekannt` (S2 folder but no known edition: another edition or a mod, extracting the
    sprites can still be attempted), `keine` (no S2 folder)."""
    w = wurzel_finden(pfad)
    if w is None:
        return {"status": "keine", "pfad": str(pfad), "edition": None, "treffer": 0, "von": 0, "fehlend": [], "abweichend": []}
    beste = None
    for eid, e in (liste or hashliste()).items():
        fehlend, abw, ok = [], [], 0
        for rel, soll in e["dateien"].items():
            f = _finde(w, rel)
            if f is None:
                fehlend.append(rel)
            elif f.stat().st_size != soll["groesse"] or sha256_datei(f) != soll["sha256"]:
                abw.append(rel)
            else:
                ok += 1
        r = {"pfad": str(w), "edition": eid, "name": e["name"], "treffer": ok, "von": len(e["dateien"]),
             "fehlend": fehlend, "abweichend": abw}
        if beste is None or ok > beste["treffer"]:
            beste = r
    beste["status"] = "erkannt" if beste["treffer"] == beste["von"] else "teilweise" if beste["treffer"] else "unbekannt"
    if beste["status"] == "unbekannt":
        beste["edition"] = None
    return beste


def lstpacker_befehl(umgebung: dict | None = None, konfig: str = "") -> list[str] | None:
    """Extractor command: RFR_LSTPACKER, then `lstpacker` from the configuration, then PATH."""
    env = os.environ if umgebung is None else umgebung
    for k in (env.get("RFR_LSTPACKER"), konfig):
        if k:
            return [k]
    p = shutil.which("lstpacker")
    return [p] if p else None


def _bmp_zu_png(bmp: Path, ziel: Path) -> bool:
    m = NAME.match(bmp.name)
    if not m or m["typ"] in ("shadow", "player"):
        return False
    img = Image.open(bmp)
    if img.mode == "P":
        idx = np.asarray(img)
        pal = np.array(img.getpalette()[:768], np.uint8).reshape(-1, 3)
        pal = np.vstack([pal, np.zeros((256 - len(pal), 3), np.uint8)])
        rgb = pal[idx]
        alpha = np.where(np.all(pal == TRANSPARENT, axis=1)[idx], 0, 255).astype(np.uint8)
    else:
        rgb = np.asarray(img.convert("RGB"))
        alpha = np.where(np.all(rgb == TRANSPARENT, axis=2), 0, 255).astype(np.uint8)
    Image.fromarray(np.dstack([rgb, alpha]).astype(np.uint8), "RGBA").save(ziel)
    return True


def _eigener_leser(lst: Path, pal_pfad: Path, ziel: Path) -> int:
    """Extract an archive with the built-in reader (kern_rfr/lst.py, no lstpacker) as `<archiv>_<index>.png`."""
    from kern_rfr import lst as leser
    pal = leser.palette_lesen(pal_pfad)
    n = 0
    for i, b in enumerate(leser.archiv_lesen(lst, pal)):
        if b is not None:
            leser.als_png(b, pal, ziel / f"{lst.stem.lower()}_{i}.png")
            n += 1
    return n


# Archives in DATA (not DATA/MBOB) whose images the `erzeugen` recipe needs: boats, map objects (well, stone, tree,
# environment …) and mission objects (statues, ruins). Built-in reader only, names `<archiv>_<index>.png`.
DATEN_ARCHIVE = ("BOOT_Z.LST", "MAP_0_Z.LST", "MIS?BOBS.LST")


def extrahieren(s2: Path, ziel: Path, befehl: list[str] | None = None, archive: str = "*_Z.LST", fortschritt=None,
                daten_archive: tuple[str, ...] = DATEN_ARCHIVE) -> dict:
    """Extract the building archives (DATA/MBOB/<archive>) of the installation, sprites as `<archiv>_<index>.png`
    (lower case, e.g. rom_z_275.png) into `ziel`. Without `befehl` the built-in LST reader (kern_rfr/lst.py) is used,
    with `befehl` an external extractor (lstpacker). Returns {archive: count, fehler: [...]}. The source is not modified."""
    ziel.mkdir(parents=True, exist_ok=True)
    pal = _finde(s2, PALETTE)
    mbob = next((c for c in (s2 / "DATA").iterdir() if c.name.lower() == "mbob"), None) if (s2 / "DATA").is_dir() else None
    if pal is None or mbob is None:
        return {"archive": {}, "fehler": [texte.m("grund.palette")]}
    out = {"archive": {}, "fehler": []}
    lsts = sorted(f for f in mbob.iterdir() if f.is_file() and fnmatch.fnmatch(f.name.lower(), archive.lower()))
    for i, lst in enumerate(lsts):
        if befehl is None:
            try:
                out["archive"][lst.name] = _eigener_leser(lst, pal, ziel)
            except Exception as e:  # noqa: BLE001 – one archive after another, errors stay visible
                out["archive"][lst.name] = 0
                out["fehler"].append(f"{lst.name}: {type(e).__name__}: {e}"[:300])
            if fortschritt:
                fortschritt(i + 1, len(lsts), lst.name)
            continue
        with tempfile.TemporaryDirectory() as tmp:
            r = subprocess.run([*befehl, "-p", str(pal), str(lst)], cwd=tmp, stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=600)
            n = 0
            for bmp in sorted(Path(tmp).rglob("*.bmp")):
                m = NAME.match(bmp.name)
                if m and _bmp_zu_png(bmp, ziel / f"{lst.stem.lower()}_{m['idx']}.png"):
                    n += 1
            out["archive"][lst.name] = n
            if r.returncode != 0 or n == 0:
                out["fehler"].append(f"{lst.name}: rc={r.returncode}, {n} Sprites")
        if fortschritt:
            fortschritt(i + 1, len(lsts), lst.name)
    if befehl is None:
        daten = s2 / "DATA"
        for lst in sorted(f for f in daten.iterdir() if f.is_file() and any(fnmatch.fnmatch(f.name.upper(), m) for m in daten_archive)):
            try:
                out["archive"][lst.name] = _eigener_leser(lst, pal, ziel)
            except Exception as e:  # noqa: BLE001 – as above: errors stay visible, continue with the next archive
                out["archive"][lst.name] = 0
                out["fehler"].append(f"{lst.name}: {type(e).__name__}: {e}"[:300])
    return out


def einrichten(pfad: str | Path, bibliothek_wurzel: Path | None = None, befehl: list[str] | None = None) -> dict:
    """Detect, then record the path and (if an extractor is available) the sprites in the library."""
    from kern_rfr import bibliothek
    r = erkennen(pfad)
    if r["status"] == "keine":
        return r
    p = bibliothek.anlegen(bibliothek_wurzel)
    werte = {"s2_pfad": r["pfad"]}
    # built-in reader by default; an explicitly configured extractor (RFR_LSTPACKER or config) takes precedence
    befehl = befehl or lstpacker_befehl(umgebung={k: v for k, v in os.environ.items() if k == "RFR_LSTPACKER"},
                                        konfig=bibliothek.config(bibliothek_wurzel).get("lstpacker", ""))
    ziel = p["wurzel"] / "originale"
    r["extraktion"] = extrahieren(Path(r["pfad"]), ziel, befehl)
    werte["originale"] = str(ziel)
    bibliothek.config_setzen(werte, bibliothek_wurzel)
    return r
