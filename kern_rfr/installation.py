"""Install location of the game.

The release ships the game in `game/` (layout.SPIEL). The setup copies it to a location the player can see and change, and sets it
up there (original data, graphics set, shortcuts). Defaults require no admin rights: Windows
`%LOCALAPPDATA%\\Programs\\RiseFromTheRoots` (the usual per-user program location), Linux `~/Games/RiseFromTheRoots`
(as used by Heroic and Lutris; visible in the Steam Deck file manager, an SD card can be chosen via "Browse").

Player data is kept portably in the game folder (`userdata/`: the Windows launchers set `RTTR_USERDATA_DIR`, the
Linux launcher sets `HOME`), nothing in the user profile. Therefore install and update never overwrite
or delete anything under `userdata/`; they only add missing files from the release (CONFIG.INI, sample savegames).
Texture packs in any `textures/` folder belong to the player as well and are never removed by an update.
`rfr-installation.json` lists the program files; an update removes program files of the previous version that the new
release no longer contains, as well as launchers of earlier releases (old launcher names, per-savegame batch files).
Everything else in the folder (deployed sets under `hd/`, DATA and GFX, own files) stays."""
from __future__ import annotations

import json
import os
import shutil
import time
from pathlib import Path

from kern_rfr import spiel as spielkopie
from kern_rfr import texte

NAME = "RiseFromTheRoots"
MARKER = "rfr-installation.json"
SPIELERDATEN = "userdata"
# Content of the per-savegame batch files of earlier Windows packages (one per shipped savegame, calling the old launcher)
KARTENSTARTER = 'call "%~dp0spielen.bat" userdata\\SAVE\\'


class InstallationsFehler(ValueError):
    pass


def vorgabe(plattform: str | None = None, env: dict | None = None, home: Path | None = None) -> Path:
    env = os.environ if env is None else env
    home = Path(home) if home else Path.home()
    if (plattform or os.name) == "nt":
        return Path(env.get("LOCALAPPDATA") or home / "AppData" / "Local") / "Programs" / NAME
    return home / "Games" / NAME


def ist_installation(ziel: Path) -> bool:
    """Folder containing an installation (marker) or a game copy from an earlier setup (launcher)."""
    return (ziel / MARKER).is_file() or spielkopie.start_datei(ziel) is not None


def info(ziel: Path) -> dict:
    """State of the target for the UI: existing installation (update) with version, savegames present."""
    m = _marker(ziel)
    return {"vorhanden": ist_installation(ziel), "version": m.get("version_release", ""), "zeit": m.get("zeit", ""),
            "spielerdaten": (ziel / SPIELERDATEN).is_dir()}


def ordner_vorschlag(gewaehlt: Path) -> Path:
    """For a folder chosen via "Browse": an empty folder or an installation is used as is, otherwise a subfolder
    RiseFromTheRoots (choosing "D:\\Games" should not scatter the game files among other games)."""
    try:
        leer = not any(gewaehlt.iterdir())
    except OSError:
        leer = True
    return gewaehlt if leer or ist_installation(gewaehlt) else gewaehlt / NAME


def _marker(ziel: Path) -> dict:
    try:
        m = json.loads((ziel / MARKER).read_text(encoding="utf-8"))
        return m if isinstance(m, dict) else {}
    except (OSError, ValueError):
        return {}


def _innerhalb(a: Path, b: Path) -> bool:
    try:
        a.relative_to(b)
        return True
    except ValueError:
        return False


def pruefen(quelle: Path, ziel: Path, anlegen: bool = False) -> None:
    """Raises InstallationsFehler with a message for the player. `anlegen` creates the target and writes a probe file:
    only then does it show whether the folder needs admin rights (C:\\Program Files) or is read-only."""
    if not str(ziel).strip() or not ziel.is_absolute():
        raise InstallationsFehler(texte.m("inst.absolut", ziel=ziel))
    q, z = quelle.resolve(), ziel.expanduser().resolve()
    if z == q:
        return
    if _innerhalb(z, q) or _innerhalb(q, z):
        raise InstallationsFehler(texte.m("inst.verschachtelt", ziel=ziel))
    if z.exists() and not z.is_dir():
        raise InstallationsFehler(texte.m("inst.datei", ziel=ziel))
    if z.is_dir() and any(z.iterdir()) and not ist_installation(z):
        raise InstallationsFehler(texte.m("inst.nicht_leer", ziel=ziel))
    if not anlegen:
        return
    probe = z / ".rfr-schreibprobe"
    try:
        z.mkdir(parents=True, exist_ok=True)
        probe.write_bytes(b"rfr")
        probe.unlink()
    except PermissionError as e:
        raise InstallationsFehler(texte.m("inst.rechte", ziel=ziel)) from e
    except OSError as e:
        raise InstallationsFehler(texte.m("inst.schreiben", ziel=ziel, fehler=e)) from e


def dateien(quelle: Path) -> list[str]:
    """All files and links under `quelle`, relative, with "/" (links to folders count as one entry)."""
    out = []
    for d, ordner, namen in os.walk(quelle):
        for o in list(ordner):
            if (Path(d) / o).is_symlink():
                namen.append(o)
                ordner.remove(o)
        out += [(Path(d) / n).relative_to(quelle).as_posix() for n in namen]
    return sorted(out)


def _spielerdaten(rel: str) -> bool:
    return rel == SPIELERDATEN or rel.startswith(SPIELERDATEN + "/")


def _in_texturen(rel: str) -> bool:
    """Below a textures/ folder: texture packs belong to the player, even those an earlier release shipped."""
    return any(t.lower() == "textures" for t in rel.split("/")[:-1])


def _alte_starter_entfernen(ziel: Path, programm: set[str]) -> int:
    """Remove launchers of earlier releases from the top level of `ziel`: the old launcher names and the per-savegame
    batch files. Only if the new release ships a current launcher, never a file the release itself contains.
    Returns the number of removed files."""
    if not programm & {spielkopie.START_LINUX, spielkopie.START_BAT}:
        return 0
    weg = 0
    for f in sorted(ziel.iterdir()):
        if f.name in programm or f.is_symlink() or not f.is_file():
            continue
        alt = f.name in spielkopie.ALTE_STARTER
        if not alt and f.suffix.lower() == ".bat" and f.stat().st_size < 4096:
            try:
                alt = KARTENSTARTER in f.read_text(encoding="utf-8", errors="replace")
            except OSError:
                pass
        if alt:
            try:
                f.unlink()
                weg += 1
            except OSError:   # in use or read-only: the new launcher works regardless
                pass
    return weg


def installieren(quelle: Path, ziel: Path, melden=print, fortschritt=None, version: str = "") -> dict:
    """Copy the game from `quelle` (game/ of the release) to `ziel` or update it there. Returns a report
    {status: neu|aktualisiert|vor_ort, ziel, dateien, entfernt, behalten}. InstallationsFehler: message for the player."""
    quelle, ziel = Path(quelle), Path(ziel).expanduser()
    pruefen(quelle, ziel, anlegen=True)
    if ziel.resolve() == quelle.resolve():
        return {"status": "vor_ort", "ziel": str(ziel), "dateien": 0, "entfernt": 0, "behalten": 0}
    vorher = ist_installation(ziel)
    alt = set(_marker(ziel).get("dateien", []))
    liste = dateien(quelle)
    programm = [r for r in liste if not _spielerdaten(r)]
    melden(texte.m("inst.start", ziel=ziel, n=len(programm), art=texte.m("inst.art.update" if vorher else "inst.art.neu")))
    behalten = 0
    for i, rel in enumerate(liste):
        q, z = quelle / rel, ziel / rel
        if _spielerdaten(rel) and (z.exists() or z.is_symlink()):
            behalten += 1          # player settings and savegames are kept
        else:
            z.parent.mkdir(parents=True, exist_ok=True)
            neu = z.with_name(z.name + ".rfrneu")
            try:
                if q.is_symlink():
                    if neu.is_symlink() or neu.exists():
                        neu.unlink()
                    neu.symlink_to(os.readlink(q))
                else:
                    shutil.copy2(q, neu)
                if z.is_dir() and not z.is_symlink():
                    shutil.rmtree(z)
                os.replace(neu, z)
            except PermissionError as e:   # Windows: a program file is in use (game still running)
                neu.unlink(missing_ok=True)
                raise InstallationsFehler(texte.m("inst.belegt", datei=z)) from e
        if fortschritt and (i % 50 == 0 or i == len(liste) - 1):
            fortschritt((i + 1) / len(liste))
    weg = 0
    for rel in sorted(alt - set(programm), reverse=True):   # program files of the previous version that no longer exist
        z = ziel / rel
        if _spielerdaten(rel) or _in_texturen(rel) or not _innerhalb(z.resolve().parent, ziel.resolve()):
            continue
        try:
            z.unlink()
            weg += 1
        except FileNotFoundError:
            pass
        p = z.parent
        while p != ziel and _innerhalb(p, ziel):
            try:
                p.rmdir()          # empty folders only
            except OSError:
                break
            p = p.parent
    weg += _alte_starter_entfernen(ziel, set(programm))
    (ziel / MARKER).write_text(json.dumps({"format": 1, "name": "Rise from the Roots", "version_release": version,
                                           "zeit": time.strftime("%Y-%m-%dT%H:%M:%S"), "quelle": str(quelle),
                                           "dateien": programm}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    b = {"status": "aktualisiert" if vorher else "neu", "ziel": str(ziel), "dateien": len(programm), "entfernt": weg, "behalten": behalten}
    melden(texte.m("inst.fertig", **b))
    return b
