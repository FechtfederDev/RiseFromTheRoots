"""Rebuild winter buildings during setup (recipe block `winter`, no model, no GPU).

Uses the same computation as the asset pipeline (`kern_rfr/winter.py`: `gebaeude`, `schatten`, `tuer`). This module
adds what the setup needs on its own:

  rezept_laden(ordner)        Header and block `winter` from a split recipe folder: index.json, whose
                              `teile.winter.ordner` lists the parts.
  originale_lesen(s2, …)      Summer and winter originals with their origin, read directly from the LST archives.
  plan_pruefen(rezepte, shas) Checks the originals against `quelle.pixel_sha256`.
  SommerHdJson / SommerSetup  Source of the summer HD images: a package in hd.json format, or the setup package
                              (`<archiv>_<index>.png`; shadows without an HD version are upscaled from the original
                              with LANCZOS).
  bauen(...)                  Rebuilds each recipe entry and writes `winter.json` atomically after each one; a restart
                              keeps finished entries (`schon_fertig`).
"""

import hashlib
import json
import os
import time
from pathlib import Path

import numpy as np
from PIL import Image

from kern_rfr import lst, texte
from kern_rfr import winter as kern

PALETTE = "GFX/PALETTE/PAL5.BBM"
FORMAT = "rfr-winter"


# ---------------------------------------------------------------- Recipe

def _json(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def _teile(ordner: Path) -> list[dict]:
    idx = _json(ordner / "index.json")
    if idx.get("art") != "liste":
        raise ValueError(f"{ordner}: Teile-Art {idx.get('art')!r} nicht unterstützt (erwartet liste)")
    return [_json(ordner / t["datei"]) for t in idx["teile"]]


def rezept_laden(ordner: Path) -> tuple[dict, list[dict]]:
    """Return (header, recipes of block `winter`) of a recipe folder; empty list without that block."""
    ordner = Path(ordner)
    idx = _json(ordner / "index.json")
    kopf = idx.get("kopf") or {}
    t = (idx.get("teile") or {}).get("winter")
    return kopf, (_teile(ordner / t["ordner"]) if t else [])


# ---------------------------------------------------------------- Originals

def pixel_sha256(a: np.ndarray) -> str:
    """Size plus raw bytes (RGBA or L), the input of `pixel_sha256`."""
    return hashlib.sha256(f"{a.shape[1]}x{a.shape[0]}:".encode() + np.ascontiguousarray(a).tobytes()).hexdigest()


class Original:
    __slots__ = ("rgba", "ursprung", "sha")

    def __init__(self, rgba: np.ndarray, ursprung: tuple[int, int]):
        self.rgba, self.ursprung, self.sha = rgba, ursprung, pixel_sha256(rgba)

    @property
    def groesse(self) -> tuple[int, int]:
        return int(self.rgba.shape[1]), int(self.rgba.shape[0])


def benoetigte_archive(rezepte: list[dict]) -> set[str]:
    out = set()
    for r in rezepte:
        out.add(r["sommer"]["archiv"])
        out.update(z["archiv"] for z in r["ziele"])
        if "tuer" in r:
            out.add(r["tuer"]["ziel"]["archiv"])
            out.add(r["tuer"]["sommer"].split("/")[0])
    return out


RTTR_ORDNER = (("nations/Babylonians",), ("addons/0x01000000", "addons/0x01000001"))


def originale_lesen(s2: Path, archive: set[str] | list[str], rttr: Path | None = None) -> dict[tuple[str, int], Original]:
    """Map (archive in lower case, index) to the original image.

    Search order: DATA/MBOB/<ARCHIV>.LST of the S2 installation and the Babylonian graphics of RttR (`rttr` =
    share/s25rttr/RTTR/assets of the game), then the add-ons (wine, leather) for indices not yet taken. Without
    `rttr` the Babylonian and add-on buildings are missing from the result."""
    from kern_rfr.s2erkennung import _finde
    s2 = Path(s2)
    pp = _finde(s2, PALETTE)
    if pp is None:   # no palette: no originals, plan_pruefen reports every recipe as missing
        return {}
    pal = lst.palette_lesen(pp)
    out: dict[tuple[str, int], Original] = {}
    for ordner in ((None,), *RTTR_ORDNER):
        for a in sorted(archive):
            for o in ordner:
                if o is None:
                    p = _finde(s2, f"DATA/MBOB/{a.upper()}.LST")
                elif rttr is not None:
                    p = _finde(Path(rttr), f"{o}/{a}.lst")
                else:
                    p = None
                if p is None:
                    continue
                try:
                    bs = lst.archiv_lesen(p, pal)
                except (OSError, lst.LstFehler):   # broken archive: its originals are missing (plan_pruefen reports them)
                    continue
                for i, b in enumerate(bs):
                    if b is not None:
                        out.setdefault((a, i), Original(b.rgba(pal), (int(b.nx), int(b.ny))))
    return out


def plan_pruefen(rezepte: list[dict], shas: dict[tuple[str, int], str | None]) -> list[str]:
    """Return whether a recipe can be planned without GPU: winter and summer original, shadow and door are present and
    their pixel checksums match the recipe. `shas`: (archive, index) -> pixel_sha256 of the available originals
    (None = present, no checksum)."""
    f = []
    for r in rezepte:
        z, so = r["ziele"][0], r["sommer"]
        w, s = (z["archiv"], z["index"]), (so["archiv"], so["index"])
        if w not in shas or s not in shas:
            f.append(texte.m("grund.w.fehlt", id=r["id"], a=f"{w[0]}/{w[1]}", b=f"{s[0]}/{s[1]}"))
            continue
        if [x for x in (shas[w], shas[s]) if x] != r["quelle"]["pixel_sha256"]:
            f.append(texte.m("grund.w.abw", id=r["id"]))
        weitere = ([(z["schatten"]["archiv"], z["schatten"]["index"])] if "schatten" in z else []) + \
                  ([(r["tuer"]["ziel"]["archiv"], r["tuer"]["ziel"]["index"])] if "tuer" in r else [])
        f += [texte.m("grund.w.weiter", id=r["id"], a=f"{a}/{i}") for a, i in weitere if (a, i) not in shas]
    return f


# ---------------------------------------------------------------- Summer sources

def _rgba(p: Path) -> np.ndarray:
    with Image.open(p) as im:
        return np.asarray(im.convert("RGBA"))


def sommer_wahl(rezepte: list[dict]) -> dict[tuple[str, int], str]:
    """Map summer (archive, index) to the pixel_sha256 of the summer original from `quelle.pixel_sha256` [winter,
    summer]. Positions for which two recipes require different originals are dropped (no unique choice)."""
    out: dict[tuple[str, int], str | None] = {}
    for r in rezepte:
        q = (r.get("quelle") or {}).get("pixel_sha256") or []
        if len(q) != 2:
            continue
        k = (r["sommer"]["archiv"], r["sommer"]["index"])
        out[k] = q[1] if out.get(k, q[1]) == q[1] else None
    return {k: v for k, v in out.items() if v}


class SommerHdJson:
    """Summer HD from a package in hd.json format: building, shadow, player layer and door."""

    def __init__(self, ordner: Path, rezepte: list[dict] | None = None):
        self.ordner = Path(ordner)
        self.hd = _json(self.ordner / "hd.json")
        self.wahl = sommer_wahl(rezepte or [])

    def _eintrag(self, archiv: str, index: int) -> dict | None:
        """Return the summer entry at (archive, index). If there are several (add-on and vanilla catapult), the
        checksum of the summer original from the winter recipe decides (`sommer_wahl`), otherwise the first entry
        without `addon_variante`."""
        alle = [e for e in self.hd["eintraege"] if e["archiv"] == archiv and e["index"] == index]
        sha = self.wahl.get((archiv, index))
        if sha:
            treffer = next((e for e in alle if e.get("pixel_sha256") == sha), None)
            if treffer:
                return treffer
        return next((e for e in alle if not (e.get("herkunft") or {}).get("addon_variante")), None)

    def bild(self, archiv: str, index: int) -> np.ndarray | None:
        e = self._eintrag(archiv, index)
        return _rgba(self.ordner / e["ebenen"]["bild"]) if e else None

    def spieler(self, archiv: str, index: int) -> np.ndarray | None:
        e = self._eintrag(archiv, index)
        if not e or "spieler" not in e["ebenen"]:
            return None
        with Image.open(self.ordner / e["ebenen"]["spieler"]) as im:
            return np.asarray(im.convert("L"))

    def schatten(self, archiv: str, index: int, schatten_index: int) -> np.ndarray | None:
        e = self._eintrag(archiv, index)
        if not e or "schatten" not in e or e["schatten"]["index"] != schatten_index:
            return None
        return _rgba(self.ordner / e["schatten"]["bild"])

    def tuer(self, archiv: str, index: int, gebaeude_index: int) -> np.ndarray | None:
        sd = next((x for x in self.hd["eintraege"] if (x.get("herkunft") or {}).get("tuer_von") == f"{archiv}/{gebaeude_index}"
                   and (x.get("herkunft") or {}).get("verfahren") != "winter"), None)
        return _rgba(self.ordner / sd["ebenen"]["bild"]) if sd and (sd["archiv"], sd["index"]) == (archiv, index) else None


class SommerSetup:
    """Summer HD from the setup package (`<archiv>_<index>.png`). Without an HD shadow in the package, the original
    shadow is upscaled with LANCZOS by the package factor. The door is used only if the package contains it as
    `<archiv>_<door index>.png`."""

    def __init__(self, ordner: Path, originale: dict[tuple[str, int], Original], faktor: int = 4):
        self.ordner, self.orig, self.f = Path(ordner), originale, faktor

    def _datei(self, archiv: str, index: int) -> np.ndarray | None:
        p = self.ordner / f"{archiv}_{index}.png"
        return _rgba(p) if p.is_file() else None

    def bild(self, archiv: str, index: int) -> np.ndarray | None:
        return self._datei(archiv, index)

    def spieler(self, archiv: str, index: int) -> np.ndarray | None:
        p = self.ordner / f"{archiv}_{index}_spieler.png"
        if not p.is_file():
            return None
        with Image.open(p) as im:
            return np.asarray(im.convert("L"))

    def schatten(self, archiv: str, index: int, schatten_index: int) -> np.ndarray | None:
        hd = self._datei(archiv, schatten_index)
        if hd is not None:
            return hd
        o = self.orig.get((archiv, schatten_index))
        if o is None:
            return None
        b, h = o.groesse
        return np.asarray(Image.fromarray(o.rgba, "RGBA").resize((b * self.f, h * self.f), Image.LANCZOS))

    def tuer(self, archiv: str, index: int, gebaeude_index: int) -> np.ndarray | None:
        return self._datei(archiv, index)


# ---------------------------------------------------------------- Rebuild

def _speichern(a: np.ndarray, ziel: Path, modus: str) -> str:
    tmp = ziel.with_name(ziel.name + ".tmp")
    Image.fromarray(a, modus).save(tmp, format="PNG")
    os.replace(tmp, ziel)
    return pixel_sha256(a)


def eintrag_sha256(r: dict, sommer_shas: dict[str, str]) -> str:
    """Recipe entry plus checksums of the summer HD inputs; a change in any of them triggers a rebuild."""
    return hashlib.sha256(json.dumps({"rezept": r, "sommer": sommer_shas}, sort_keys=True).encode()).hexdigest()


def nachrechnen(r: dict, orig: dict[tuple[str, int], Original], sommer, ziel: Path) -> dict:
    """Rebuild one recipe of block `winter`: winter building (including player layer), shadow and open door into
    `ziel/` (`<archiv>_<index>.png`, `_schatten.png`, `_spieler.png`). Returns a report with `status` ok |
    ohne_sommer | ohne_original, `dateien` {name: pixel_sha256} and `masse`."""
    t0 = time.monotonic()
    z, so, f, p = r["ziele"][0], r["sommer"], int(r["faktor"]), r["parameter"]
    b = {"id": r["id"], "ziel": f"{z['archiv']}/{z['index']}", "dateien": {}, "status": "ok", "fehler": ""}
    s_o, w_o = orig.get((so["archiv"], so["index"])), orig.get((z["archiv"], z["index"]))
    if s_o is None or w_o is None:
        return {**b, "status": "ohne_original", "fehler": texte.m("grund.w.ohne", a=f"{so['archiv']}/{so['index']}", b=b["ziel"])}
    hd = sommer.bild(so["archiv"], so["index"])
    if hd is None:
        return {**b, "status": "ohne_sommer", "fehler": texte.m("grund.w.sommer", a=f"{so['archiv']}/{so['index']}")}
    ein = {"bild": pixel_sha256(hd)}
    sp = sommer.spieler(so["archiv"], so["index"])
    if sp is not None:
        ein["spieler"] = pixel_sha256(sp)
    g = kern.gebaeude(s_o.rgba, s_o.ursprung, w_o.rgba, w_o.ursprung, hd, f, p, sp)
    ziel.mkdir(parents=True, exist_ok=True)
    stamm = f"{z['archiv']}_{z['index']}"
    b["dateien"][f"{stamm}.png"] = _speichern(g["bild"], ziel / f"{stamm}.png", "RGBA")
    if g["spieler"] is not None:
        b["dateien"][f"{stamm}_spieler.png"] = _speichern(g["spieler"], ziel / f"{stamm}_spieler.png", "L")
    b["masse"] = g["masse"]
    if "schatten" in z:
        si = z["schatten"]["index"]
        ss, ws = orig.get((so["archiv"], si)), orig.get((z["archiv"], si))
        hd_s = sommer.schatten(so["archiv"], so["index"], si)
        if ss is None or ws is None or hd_s is None:
            b["fehler"] = texte.m("grund.w.schatten", i=si)
        else:
            ein["schatten"] = pixel_sha256(hd_s)
            res = kern.schatten(ss.rgba, ss.ursprung, ws.rgba, ws.ursprung, hd_s, f, ss.sha == ws.sha)
            b["dateien"][f"{stamm}_schatten.png"] = _speichern(res, ziel / f"{stamm}_schatten.png", "RGBA")
    if "tuer" in r:
        ta, ti = r["tuer"]["ziel"]["archiv"], r["tuer"]["ziel"]["index"]
        sa, si = r["tuer"]["sommer"].split("/")
        st, wt = orig.get((sa, int(si))), orig.get((ta, ti))
        bild = sommer.tuer(sa, int(si), so["index"])
        if st is None or wt is None or bild is None:
            b["tuer"] = "fehlt"
        else:
            ein["tuer"] = pixel_sha256(bild)
            b["dateien"][f"{ta}_{ti}.png"] = _speichern(kern.tuer(bild, st.ursprung, wt.ursprung, wt.groesse, f),
                                                        ziel / f"{ta}_{ti}.png", "RGBA")
            b["tuer"] = f"{ta}/{ti}"
    b["eintrag_sha256"] = eintrag_sha256(r, ein)
    b["sekunden"] = round(time.monotonic() - t0, 2)
    return b


def _pixel_datei(p: Path) -> str | None:
    try:
        with Image.open(p) as im:
            a = np.asarray(im if im.mode == "L" else im.convert("RGBA"))
        return pixel_sha256(a)
    except (OSError, ValueError):
        return None


def schon_fertig(r: dict, frueher: dict | None, sommer, ziel: Path) -> bool:
    """Return whether an entry can be reused: the previous report is ok, the recipe entry and summer inputs are
    unchanged (`eintrag_sha256`), and every file in the package still has the same pixels."""
    if not frueher or frueher.get("status") != "ok" or not frueher.get("dateien"):
        return False
    so = r["sommer"]
    hd = sommer.bild(so["archiv"], so["index"])
    if hd is None:
        return False
    ein = {"bild": pixel_sha256(hd)}
    sp = sommer.spieler(so["archiv"], so["index"])
    if sp is not None:
        ein["spieler"] = pixel_sha256(sp)
    z = r["ziele"][0]
    if "schatten" in z and f"{z['archiv']}_{z['index']}_schatten.png" in frueher["dateien"]:
        hs = sommer.schatten(so["archiv"], so["index"], z["schatten"]["index"])
        if hs is not None:
            ein["schatten"] = pixel_sha256(hs)
    if "tuer" in r and frueher.get("tuer") not in (None, "fehlt"):
        sa, si = r["tuer"]["sommer"].split("/")
        t = sommer.tuer(sa, int(si), so["index"])
        if t is not None:
            ein["tuer"] = pixel_sha256(t)
    if frueher.get("eintrag_sha256") != eintrag_sha256(r, ein):
        return False
    return all(_pixel_datei(ziel / n) == s for n, s in frueher["dateien"].items())


def laden(ziel: Path) -> dict[str, dict]:
    try:
        d = _json(Path(ziel) / "winter.json")
        return {e["id"]: e for e in d.get("eintraege", []) if isinstance(e, dict) and isinstance(e.get("id"), str)}
    except (OSError, ValueError, AttributeError):
        return {}


def schreiben(ziel: Path, berichte: list[dict], kopf: dict) -> dict:
    """Write `winter.json` atomically: header (recipe, wall light strength of the package) and one report per recipe."""
    ziel.mkdir(parents=True, exist_ok=True)
    d = {"format": FORMAT, "version": 1, **kopf, "zeit": time.strftime("%FT%T"),
         "ok": sum(1 for b in berichte if b.get("status") == "ok"), "gesamt": len(berichte),
         "tueren": sum(1 for b in berichte if b.get("tuer") not in (None, "fehlt")), "eintraege": berichte}
    tmp = ziel / "winter.json.tmp"
    tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, ziel / "winter.json")
    return d


def bauen(rezepte: list[dict], orig: dict[tuple[str, int], Original], sommer, ziel: Path, kopf: dict | None = None):
    """For each recipe, reuse finished results (`schon_fertig`) or rebuild, writing `winter.json` after each entry.
    Yields (index, recipe, report, overall progress) per recipe."""
    ziel = Path(ziel)
    frueher = laden(ziel)
    berichte: list[dict] = []
    for i, r in enumerate(rezepte):
        if schon_fertig(r, frueher.get(r["id"]), sommer, ziel):
            b = {**frueher[r["id"]], "uebersprungen": True}
        else:
            b = nachrechnen(r, orig, sommer, ziel)
            if b["status"] != "ok":
                for n in (frueher.get(r["id"]) or {}).get("dateien", {}):
                    (ziel / n).unlink(missing_ok=True)   # no stale winter image for an entry without result
        berichte.append(b)
        rest = [frueher[x["id"]] for x in rezepte[i + 1:] if x["id"] in frueher]
        yield i, r, b, schreiben(ziel, berichte + rest, kopf or {})
