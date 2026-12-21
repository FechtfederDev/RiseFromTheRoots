"""Folder and file names at the top level of the release package, and the move from the layout of earlier releases.

The package build, the setup and the converter take these names from here only. Earlier releases used German names
(`FRUEHER`). Extracting a new release over an old one leaves both side by side; `umziehen` then merges the old game
folder into the new one and removes the rest of the old layout:

- Game folder: everything the new release does not ship itself moves over (installed graphics sets under `hd/`, the
  Settlers II data, computed figures, own files). Under `userdata/` (settings, savegames, replays) the old file wins,
  elsewhere the new program file. Launchers of earlier releases are removed, the old folder is deleted afterwards.
- Recipe, licences, figures material and the old guide only come from the release; the old copies are deleted, as is
  the old guide inside the game folder (`FRUEHER_IM_SPIEL`).
- Paths into the old layout in the library's config.json and shortcuts pointing to the old game folder are rewritten.

Nothing is touched unless the new folder exists next to the old one (a completely extracted new release)."""
from __future__ import annotations

import os
import shutil
from pathlib import Path

SPIEL = "game"            # game: launcher, program, hd/ (graphics sets), userdata/ (settings, savegames)
REZEPT = "recipe"         # recipe of the graphics set
LIZENZEN = "licenses"     # licence texts
FIGUREN = "figures"       # material of the Babylonian figures
ANLEITUNG = "README.md"   # guide (German and English)
SPIEL_ANLEITUNG = "README.txt"   # guide inside the Windows game folder
# Names of earlier releases → current name
ALTES_SPIEL = "spiel"
FRUEHER = {ALTES_SPIEL: SPIEL, "rezept": REZEPT, "lizenzen": LIZENZEN, "figuren": FIGUREN, "LIESMICH.md": ANLEITUNG}
FRUEHER_IM_SPIEL = {"LIESMICH.txt": SPIEL_ANLEITUNG}
SPIELERDATEN = "userdata"


def _ist_link(p: Path) -> bool:
    return p.is_symlink() or (hasattr(p, "is_junction") and p.is_junction())


def _entfernen(p: Path) -> None:
    if p.is_dir() and not _ist_link(p):
        shutil.rmtree(p)
    else:
        p.unlink()


def _mischen(alt: Path, neu: Path, alt_gewinnt: bool, fehler: list[str], oben: bool = False) -> int:
    """Move entries of `alt` that `neu` lacks (whole subtrees at once). On a conflict between two files the old one
    replaces the new one only if `alt_gewinnt`; at the top (`oben`) this holds below `userdata/`. Returns the number of
    moved entries; errors (file in use, read-only) go to `fehler`."""
    n = 0
    for q in sorted(alt.iterdir()):
        z = neu / q.name
        gewinnt = alt_gewinnt or (oben and q.name == SPIELERDATEN)
        try:
            if not (z.exists() or z.is_symlink()):
                os.replace(q, z)
                n += 1
            elif q.is_dir() and not _ist_link(q) and z.is_dir() and not _ist_link(z):
                n += _mischen(q, z, gewinnt, fehler)
            elif gewinnt:
                _entfernen(z)
                os.replace(q, z)
                n += 1
        except OSError as e:
            fehler.append(f"{q}: {e}")
    return n


def spiel_umziehen(alt: Path, neu: Path) -> dict:
    """Merge the old game folder `alt` into `neu` (see module docstring) and delete `alt` if everything moved.
    Returns {"verschoben": n, "starter": removed old launchers, "fehler": [...]}; never raises."""
    from kern_rfr import installation
    fehler: list[str] = []
    try:
        programm = {p.name for p in neu.iterdir()}
    except OSError as e:
        return {"verschoben": 0, "starter": 0, "fehler": [f"{neu}: {e}"]}
    n = _mischen(alt, neu, False, fehler, oben=True)
    weg = installation._alte_starter_entfernen(neu, programm)
    if not fehler:
        try:
            shutil.rmtree(alt)
        except OSError as e:
            fehler.append(f"{alt}: {e}")
    return {"verschoben": n, "starter": weg, "fehler": fehler}


def _config_umschreiben(wurzel: Path, bib: Path | None) -> list[str]:
    """String values of the library config pointing into an old folder of `wurzel` that no longer exists now point
    to its current name. Returns the changed keys."""
    from kern_rfr import bibliothek
    c = bibliothek.config(bib)
    neu = {}
    for k, v in c.items():
        if not isinstance(v, str) or not v:
            continue
        for alt, jetzt in FRUEHER.items():
            a = wurzel / alt
            if (a.exists() or not (wurzel / jetzt).exists()):
                continue
            try:
                rest = Path(v).relative_to(a)
            except ValueError:
                continue
            neu[k] = str(wurzel / jetzt / rest) if rest.parts else str(wurzel / jetzt)
    if neu and bibliothek.pfade(bib)["config"].is_file():
        bibliothek.config_setzen(neu, bib)
    return sorted(neu)


def umziehen(wurzel: Path, bib: Path | None = None, melden=None, **vk) -> dict:
    """Move a release folder `wurzel` from an earlier layout to the current one (module docstring). `bib`: library
    root (None: default), `vk`: test parameters of `verknuepfung.nachziehen`. Returns {"spiel": report or None,
    "entfernt": [old names], "config": [keys], "verknuepfungen": {...}}; never raises."""
    from kern_rfr import texte, verknuepfung
    wurzel = Path(wurzel)
    out = {"spiel": None, "entfernt": [], "config": [], "verknuepfungen": {}}
    for alt, jetzt in FRUEHER.items():
        a, n = wurzel / alt, wurzel / jetzt
        if not (a.exists() or a.is_symlink()) or not n.exists() or n.is_dir() != a.is_dir():
            continue
        try:
            if jetzt != SPIEL:
                _entfernen(a)
                out["entfernt"].append(alt)
                continue
            out["spiel"] = spiel_umziehen(a, n)
        except OSError as e:
            out["spiel"] = out["spiel"] or {"verschoben": 0, "starter": 0, "fehler": [f"{a}: {e}"]}
            continue
        if melden:
            melden(texte.m("inst.umzug", alt=a, neu=n, n=out["spiel"]["verschoben"]))
            for f in out["spiel"]["fehler"][:5]:
                melden(texte.m("inst.umzug_fehler", fehler=f))
    for alt, jetzt in FRUEHER_IM_SPIEL.items():
        a = wurzel / SPIEL / alt
        if a.is_file() and (wurzel / SPIEL / jetzt).is_file():
            try:
                a.unlink()
                out["entfernt"].append(f"{SPIEL}/{alt}")
            except OSError:
                pass
    try:
        out["config"] = _config_umschreiben(wurzel, bib)
    except (OSError, ValueError):
        pass
    if out["spiel"] and not out["spiel"]["fehler"]:   # shortcuts of the old game folder, once after the move
        out["verknuepfungen"] = verknuepfung.nachziehen(wurzel / SPIEL, frueher=wurzel / ALTES_SPIEL, **vk)
        if melden:
            for z in verknuepfung.zeilen(out["verknuepfungen"]):
                melden(z)
    return out
