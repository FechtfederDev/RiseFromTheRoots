"""Prepare the game copy of the release: copy the player's original game data into the game folder.

Return to the Roots needs the DATA and GFX folders of The Settlers II in its own folder and rejects symlinks there.
Linux release: `<spiel>/share/s25rttr/S2/`, Windows package: `<spiel>/` directly. File names are
upper-cased (DOS spelling as on the CD; some copies are lower case). The source is only read.

Rise from the Roots is playable only with a deployed graphics set (`grafikset`); without one only Return to the Roots
starts, with an error message. The setup therefore offers "start game" and the start menu and desktop shortcuts only
when `grafikset` reports a set."""
import json
import os
import shutil
from pathlib import Path

from kern_rfr import texte

ORDNER = ("DATA", "GFX")


def daten_ziel(spiel: Path) -> Path:
    """Folder in which the game looks for DATA and GFX."""
    return spiel if not (spiel / "share").is_dir() and (spiel / "RTTR").is_dir() else spiel / "share" / "s25rttr" / "S2"


def s2_dateien(s2: Path) -> dict[str, Path]:
    """{'DATA/…' upper-cased: file} of the S2 installation, DATA and GFX only (folder case does not matter)."""
    out = {}
    for oben in sorted(s2.iterdir()):
        if oben.is_dir() and oben.name.upper() in ORDNER:
            for f in sorted(oben.rglob("*")):
                if f.is_file():
                    out["/".join((oben.name, *f.relative_to(oben).parts)).upper()] = f
    return out


def _gleich(ziel: Path, dateien: dict[str, Path]) -> bool:
    return all((ziel / r).is_file() and not (ziel / r).is_symlink() and (ziel / r).stat().st_size == f.stat().st_size
               for r, f in dateien.items())


def s2_einsetzen(s2: Path, spiel: Path) -> dict:
    """Copy DATA and GFX to `daten_ziel(spiel)`, first into `<ordner>.neu`, then rename. Does nothing if everything is
    already present (name and size). Returns {status: kopiert|vorhanden, dateien, mb, ziel}; OSError if DATA or GFX is
    missing in the source or the disk is full (the previous state is kept)."""
    dateien = s2_dateien(s2)
    fehlt = [o for o in ORDNER if not any(r.startswith(o + "/") for r in dateien)]
    if fehlt:
        raise OSError(texte.m("grund.s2daten", ordner=s2, was=" + ".join(fehlt)))
    ziel = daten_ziel(spiel)
    info = {"dateien": len(dateien), "mb": round(sum(f.stat().st_size for f in dateien.values()) / 2**20), "ziel": str(ziel)}
    if _gleich(ziel, dateien):
        return {"status": "vorhanden", **info}
    neu = {o: ziel / f"{o}.neu" for o in ORDNER}
    try:
        for o in ORDNER:
            shutil.rmtree(neu[o], ignore_errors=True)
        for r, f in dateien.items():
            o, rest = r.split("/", 1)
            z = neu[o] / rest
            z.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f, z)
        for o in ORDNER:
            shutil.rmtree(ziel / o, ignore_errors=True)
            os.replace(neu[o], ziel / o)
    finally:
        for o in ORDNER:
            shutil.rmtree(neu[o], ignore_errors=True)
    return {"status": "kopiert", **info}


# Always shipped with the release (custom 3D assets only), therefore not counted as a graphics set
IMMER_DABEI = ("eigenbau",)


def grafikset(spiel: Path) -> dict[str, int]:
    """Deployed graphics sets of the game: {package: number of graphics} from `<spiel>/hd/<paket>/hd.json`, only packages
    with at least one graphic (ground packages have no entries) and without the bundled custom package. Empty means no
    graphics set: the game is not playable yet (no start, no shortcut)."""
    out = {}
    hd = Path(spiel) / "hd"
    try:
        pakete = sorted(d for d in hd.iterdir() if d.is_dir() and d.name not in IMMER_DABEI and "." not in d.name)
    except OSError:
        return out
    for d in pakete:
        try:
            n = len(json.loads((d / "hd.json").read_text(encoding="utf-8")).get("eintraege") or [])
        except (OSError, ValueError, AttributeError):
            continue
        if n:
            out[d.name] = n
    return out


START_WIN = "RiseFromTheRootsClient.exe"   # Windows launcher without console window
START_BAT = "RiseFromTheRoots.bat"         # Windows fallback launcher with console window
START_LINUX = "RiseFromTheRoots.sh"        # Linux launcher
ALTE_STARTER = ("spielen.sh", "spielen.bat")   # launcher names of earlier releases, recognised but no longer shipped


def start_datei(spiel: Path, plattform: str | None = None) -> Path | None:
    """Launcher of the game copy: Linux RiseFromTheRoots.sh, Windows RiseFromTheRootsClient.exe, else
    RiseFromTheRoots.bat. Game copies of earlier releases are recognised by their old launcher names."""
    win, linux = (START_WIN, START_BAT, ALTE_STARTER[1]), (START_LINUX, ALTE_STARTER[0])
    namen = (*win, *linux) if (plattform or os.name) == "nt" else (*linux, *win)
    return next((spiel / n for n in namen if (spiel / n).is_file()), None)


def hd_schreiben(ziel: Path, d: dict) -> None:
    """Write hd.json atomically (first `hd.json.tmp`, then rename)."""
    ziel.mkdir(parents=True, exist_ok=True)
    tmp = ziel / "hd.json.tmp"
    tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, ziel / "hd.json")


def einsetzbar(ziel: Path, d: dict) -> list[dict]:
    """Remove entries of `d` (hd.json in `ziel`) whose image, shadow or light is missing and record them under
    `rueckfall` (the game falls back to the original instead of failing); rewrite hd.json if anything changed. Returns the
    removed entries. Standard library only: used for both the FLUX set (sommerbau) and the SDXL set (setup_sdxl)."""
    neu = []
    bleibt = []
    for e in d["eintraege"]:
        teile = [*e.get("ebenen", {}).values(), (e.get("schatten") or {}).get("bild"), e.get("licht")]
        fehlt = [x for x in teile if x and not (ziel / x).is_file()]
        if fehlt:
            neu.append({"stelle": f"{e.get('archiv')}/{e.get('index')}", "status": "datei_fehlt", "grund": fehlt[0]})
        else:
            bleibt.append(e)
    if neu:
        d["eintraege"] = bleibt
        d["rueckfall"] = d.get("rueckfall", []) + neu
        hd_schreiben(ziel, d)
    return neu
