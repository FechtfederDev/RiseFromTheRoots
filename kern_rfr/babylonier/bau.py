"""Build the Babylonian figures on the player's machine and install them into the game.

Inputs: the player's S2 copy (ROM_BOBS.LST, JOBS.BOB, PAL5.BBM), the artwork by Spikeone (`<daten>/quelle/`) and the
numbers taken from RttR (`<daten>/tabellen.json`). Output: `jobs.bob/` (288 overlays past the end of JOBS.BOB, archive
index 2365-2652, plus mapping.links for jobs 93-98) and `rom_bobs.lst/` (fight images of the ranks listed in
figuren.json, ids 1810-2139). Every file is checked against its reference checksum (`<daten>/figuren.json`); if one
differs, `einsetzen` installs nothing and the Babylonians keep the Roman figures, as in RttR. Fight images that are not
built fall back to the Roman image per id.
"""
import hashlib
import json
import shutil
from pathlib import Path

import numpy as np
from PIL import Image

from . import bronze, erkunder, grund, kampf, loecher

ORDNER = ("jobs.bob", "rom_bobs.lst")
LINKS = "mapping.links"
FERTIG = "fertig"         # quelle/fertig/<ORDNER>/: finished images, copied as they are (e.g. own attack animations)
LINKS_KOPF = "Babylonier Job 93-98: Overlays hinter dem Ende des JOBS.BOB (Archivindex = Overlay + 96)"
ZIEL = Path("assets") / "overrides"      # relative to the RTTR folder of the game


def pixel_summe(p: Path) -> str:
    """Checksum of a BMP over mode, size, palette and indices (independent of how Pillow encodes the file)."""
    im = Image.open(p)
    a = np.asarray(im)
    pal = bytes(im.getpalette()[:768]) if im.mode == "P" else b""
    return hashlib.sha256(f"{im.mode}{a.shape}".encode() + pal + a.tobytes()).hexdigest()


def daten_laden(daten: Path) -> tuple[dict, dict]:
    return (json.loads((daten / "tabellen.json").read_text(encoding="utf-8")),
            json.loads((daten / "figuren.json").read_text(encoding="utf-8")))


def quellen_pruefen(daten: Path, manifest: dict) -> list[str]:
    """Check the source files against figuren.json: missing, modified, unknown."""
    q = daten / "quelle"
    fehler = [f"{rel}: {'fehlt' if not (q / rel).is_file() else 'verändert'}" for rel, e in manifest["quellen"].items()
              if not (q / rel).is_file() or hashlib.sha256((q / rel).read_bytes()).hexdigest() != e["sha256"]]
    fremd = sorted(p.relative_to(q).as_posix() for p in q.rglob("*") if p.is_file()) if q.is_dir() else []
    return fehler + [f"{rel}: nicht in figuren.json" for rel in fremd if rel not in manifest["quellen"]]


def rechnen(s2: Path, daten: Path, ziel: Path, raenge=None, jobs_auch: bool = True) -> dict:
    """Build all images into `ziel/{jobs.bob,rom_bobs.lst}` (recreated) and compare them with the reference.
    `raenge` and `jobs_auch` restrict the build to a part; only that part of the reference is then expected.
    Returns {bilder, gleich, abweichend: [file, ...], fehlend: [file, ...]}."""
    tab, manifest = daten_laden(daten)
    alle_raenge = list(manifest.get("kampf_raenge", range(5)))
    raenge = alle_raenge if raenge is None else list(raenge)
    if fehler := quellen_pruefen(daten, manifest):
        raise ValueError("Material der Babylonier-Figuren beschädigt: " + "; ".join(fehler[:3]))
    arbeit = ziel.parent / (ziel.name + ".material")
    try:
        quelle = material(s2, daten, manifest, arbeit)
        grund.einrichten(quelle, tab, grund.Originale(s2))
        kampf.ursprung.cache_clear()
        kampf._KAND.clear()
        shutil.rmtree(ziel, ignore_errors=True)
        jobs = ziel / "jobs.bob"
        jobs.mkdir(parents=True)
        (ziel / "rom_bobs.lst").mkdir()
        if jobs_auch:
            links, neu = grund.mapping_neu(grund.mapping_links_rttr())
            erk = {erkunder.bildindex(d, s): erkunder.erkunder(d, s)[0] for s in range(8) for d in range(6)}
            for alt, ov in neu.items():
                b = erk[alt] if alt in erk else grund.lade_bmp(next((quelle / "laufset").glob(f"{alt}.*.bmp")))
                if alt in bronze.LAUFSET and alt not in erk:
                    b = bronze.laufbild(b)
                grund.schreibe_bmp(grund.zu_spielerfarbe(b), jobs, ov + grund.NUM_BODY_IMAGES)
            grund.schreibe_links(links, jobs / LINKS, LINKS_KOPF)
        for rang in raenge:
            for zid, (b, *_rest) in kampf.alle(rang).items():
                grund.schreibe_bmp(grund.zu_spielerfarbe(b), ziel / "rom_bobs.lst", zid)
        ids = {zid for rang in raenge for zid in kampf_ids(rang)}
        fertig = {rel: f for rel, f in fertige(quelle).items()       # only the part that is built
                  if (jobs_auch and rel.startswith("jobs.bob/")) or (rel.startswith("rom_bobs.lst/") and _id(rel) in ids)}
        for rel, f in fertig.items():
            if (jobs_auch or not rel.startswith("jobs.bob/")) and any((ziel / rel).parent.glob(f"{_id(rel)}.*")):
                raise ValueError(f"Fertiges Bild {rel} doppelt (wird schon gerechnet)")
        for rel, f in fertig.items():
            shutil.copyfile(f, ziel / rel)
    finally:
        shutil.rmtree(arbeit, ignore_errors=True)
    soll = manifest["soll"]
    if not jobs_auch or raenge != alle_raenge:
        soll = {rel: s for rel, s in soll.items() if rel in fertig or (rel.startswith("jobs.bob/") and jobs_auch)
                or (rel.startswith("rom_bobs.lst/") and _id(rel) in ids)}
    return vergleichen(ziel, soll)


def _id(rel: str) -> int:
    return int(rel.split("/")[1].split(".")[0])


def fertige(quelle: Path) -> dict[str, Path]:
    """Finished images under `quelle/fertig/{jobs.bob,rom_bobs.lst}/<id>.player.nx<X>.ny<Y>.bmp` by output path. They
    are used unchanged, e.g. own attack and defence images; ids without an image fall back to the Roman image."""
    return {f"{o}/{f.name}": f for o in ORDNER for f in sorted((quelle / FERTIG / o).glob("*.bmp"))}


def kampf_ids(rang: int, kampf: dict | None = None) -> set[int]:
    """Fight image ids of the Babylonians for one rank (per side 8 attack, 3 x 8 defence, 1 hit)."""
    tabelle = (kampf or grund.Z.tabellen["kampf"])["Babylonians"][rang]
    return {zid for s in tabelle for zid in (*s["angriff"], *(i for a in s["abwehr"] for i in a), s["treffer"])}


def material(s2: Path, daten: Path, manifest: dict, arbeit: Path) -> Path:
    """Folder with the complete drawings: `<daten>/quelle` if nothing has holes, otherwise a copy in `arbeit` whose holes
    (figuren.json `loecher`) are restored from the S2 copy and checked against the checksum of the full drawing.
    Raises ValueError if one does not match (different S2 edition)."""
    loch = manifest.get("loecher") or {}
    if not loch:
        return daten / "quelle"
    shutil.rmtree(arbeit, ignore_errors=True)
    shutil.copytree(daten / "quelle", arbeit)
    bilder = dict(loecher.originale(s2))
    falsch = []
    for rel, e in sorted(loch.items()):
        loecher.fuellen(daten / "quelle" / rel, e["loecher"], bilder, arbeit / rel)
        if pixel_summe(arbeit / rel) != e["summe"]:
            falsch.append(rel)
    if falsch:
        raise ValueError(f"Löcher der Babylonier-Figuren passen nicht zur S2-Kopie: {', '.join(falsch[:3])}")
    return arbeit


def vergleichen(ordner: Path, soll: dict) -> dict:
    """Compare the files in `ordner` with the reference (pixel checksum per BMP, SHA-256 for mapping.links)."""
    da = {f"{o}/{p.name}": p for o in ORDNER for p in sorted((ordner / o).glob("*")) if p.is_file()}
    abweichend, gleich = [], 0
    for rel, p in da.items():
        ist = hashlib.sha256(p.read_bytes()).hexdigest() if p.name == LINKS else pixel_summe(p)
        if soll.get(rel) == ist:
            gleich += 1
        else:
            abweichend.append(rel)
    return {"bilder": len(da), "gleich": gleich, "abweichend": abweichend, "fehlend": sorted(set(soll) - set(da))}


S2_DATEIEN = (("GFX", "PALETTE", "PAL5.BBM"), ("DATA", "CBOB", "ROM_BOBS.LST"), ("DATA", "BOBS", "JOBS.BOB"))


def s2_fehlt(s2: Path) -> list[str]:
    """Files of the S2 copy needed for the build that are missing."""
    fehlt = []
    for teile in S2_DATEIEN:
        try:
            grund._datei(s2, *teile)
        except FileNotFoundError:
            fehlt.append("/".join(teile))
    return fehlt


def rttr_ordner(spiel: Path) -> Path:
    """RTTR folder of an installation: `<spiel>/RTTR` on Windows, `<spiel>/share/s25rttr/RTTR` on Linux."""
    return spiel / "RTTR" if (spiel / "RTTR").is_dir() and not (spiel / "share").is_dir() else spiel / "share" / "s25rttr" / "RTTR"


def einsetzen(s2: Path, daten: Path, rttr: Path, arbeit: Path | None = None) -> dict:
    """Build the figures (in `arbeit`, default `<rttr>/assets/overrides.neu`) and move them to
    `<rttr>/assets/overrides/{jobs.bob,rom_bobs.lst}` only if every file matches the reference; otherwise none of our
    folders is left there. An installation that already matches the reference is kept (status vorhanden).
    Returns {status: eingesetzt|vorhanden|abweichend|ohne_daten, bilder, gleich, abweichend, fehlend, ziel}."""
    ziel = rttr / ZIEL
    if not (daten / "figuren.json").is_file():
        return {"status": "ohne_daten", "ziel": str(ziel)}
    if all((ziel / o).is_dir() for o in ORDNER):
        da = vergleichen(ziel, daten_laden(daten)[1]["soll"])
        if not da["abweichend"] and not da["fehlend"]:
            return {"status": "vorhanden", **da, "ziel": str(ziel)}
    tmp = arbeit or rttr / "assets" / "overrides.neu"
    for o in ORDNER:   # the old state differs from the reference: remove it even if the build below fails
        shutil.rmtree(ziel / o, ignore_errors=True)
    try:
        erg = rechnen(s2, daten, tmp)
        if erg["abweichend"] or erg["fehlend"]:
            return {"status": "abweichend", **erg, "ziel": str(ziel)}
        ziel.mkdir(parents=True, exist_ok=True)
        for o in ORDNER:
            shutil.move(tmp / o, ziel / o)
        return {"status": "eingesetzt", **erg, "ziel": str(ziel)}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
