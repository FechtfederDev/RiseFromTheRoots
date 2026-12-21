"""Core of the HD terrain packages, shared by the asset pipeline and the setup.

Each material (lush grass, dry grass, soil, clover, …) is a tileable texture from a CC0 source (ambientCG: colour,
height, AO), recoloured to a target colour, with its relief lit offline by the game's fixed sun (frame::SUN_X/SUN_Y,
core/glsl/sun.glsl SUN_LIGHT) and the height stored in the alpha channel for blending. For each terrain type
(gl_meadow1–3, gl_meadowFlowers, …) world-space noise (2–8 nodes) blends the materials with a height blend: hard,
natural edges instead of cross-fades. This mirrors the terrain shader in numpy, so tiles and previews can be built
offline.

Preview on real game frames: three probe packages (meadows black, grey and code colours) yield per pixel the game's
shading (height, variation), the share of each terrain type and everything drawn on top (objects, litter, roads):
image = B + (G − B)/g · Σ_k f_k · colour_k(world).
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import numpy as np
from PIL import Image

from kern_rfr import netz, texte


LUMA = np.array([0.299, 0.587, 0.114])
NODE_DX = 56.0
GROUND_Y_SCALE = 1.7320508
SUN_LIGHT = np.array([-0.55, 0.45, 0.70])  # x right, y forward (down in the image), z up; core/glsl/sun.glsl
PX_PRO_KNOTEN = 224  # same as the HD buildings (factor 4)
SONDE_GRAU = 128 / 255
WIESEN = ("gl_meadow1", "gl_meadow2", "gl_meadow3", "gl_meadowFlowers")
# --- Locations, sources, writing (set by the caller) ------------------------------------------------------------
# QUELLEN: folders with the CC0 sources (one subfolder per asset with *_Color.jpg etc.), searched in this order.
# SUCHORTE: folders with finished terrain packages (base of an overlay build); ZIELORT: folder for new packages.
# The setup points them to its working folder (kette_bauen).
QUELLEN: list[Path] = []
SUCHORTE: list[Path] = []
ZIELORT: Path | None = None
# CC0 sources: asset → licence (every source is listed in docs/LICENSES.md)
CC0 = {"Grass003": "ambientCG, CC0 1.0", "Grass004": "ambientCG, CC0 1.0", "Grass005": "ambientCG, CC0 1.0",
       "Grass006": "ambientCG, CC0 1.0", "Grass007": "ambientCG, CC0 1.0", "Ground037": "ambientCG, CC0 1.0",
       "Ground054": "ambientCG, CC0 1.0", "Ground080": "ambientCG, CC0 1.0", "Moss002": "ambientCG, CC0 1.0",
       "Rock030": "ambientCG, CC0 1.0", "Gravel043": "ambientCG, CC0 1.0", "Ground036": "ambientCG, CC0 1.0",
       "Ground039": "ambientCG, CC0 1.0", "Snow004": "ambientCG, CC0 1.0", "Moss001": "ambientCG, CC0 1.0",
       "Ground082S": "ambientCG, CC0 1.0", "Ice001": "ambientCG, CC0 1.0", "Ice004": "ambientCG, CC0 1.0"}
KARTEN = ("Color", "Displacement", "AmbientOcclusion")   # the maps read by _quelle
# provenance text of a built package (field "quelle" in hd.json and first line of LIZENZ.txt)
BAU_QUELLE = "built from the Rise from the Roots terrain recipe "
LIZENZ_QUELLEN = "Sources (ambientCG, CC0 1.0):\n"


def lizenz_text(name: str, quellen) -> str:
    """LIZENZ.txt of a terrain package: provenance and the complete list of CC0 sources."""
    return f"Terrain textures {name}, {BAU_QUELLE}{name}.\n" + LIZENZ_QUELLEN + "".join(f"- {q}\n" for q in quellen)
QUELLE_URL = "https://ambientcg.com/get?file={asset}_2K-JPG.zip"


def vorhandenes_paket(name: str) -> Path:
    """Return the first finished package `name` (with hd.json) in SUCHORTE; raise FileNotFoundError otherwise."""
    for d in SUCHORTE:
        if (Path(d) / name / "hd.json").is_file():
            return Path(d) / name
    raise FileNotFoundError(f"Bodenpaket {name} fehlt (gesucht in {[str(d) for d in SUCHORTE]})")


def paket_ordner(name: str) -> Path:
    if ZIELORT is None:
        raise ValueError("kern_rfr.boden.ZIELORT ist nicht gesetzt (oder ziel angeben)")
    return Path(ZIELORT) / name


def _kopie(basis: Path, paket: Path) -> None:
    """Copy the base package to `paket` (cp --reflink on Linux, otherwise shutil); pixels and bytes stay identical."""
    import shutil
    import subprocess
    if os.name == "posix" and shutil.which("cp"):
        subprocess.run(["cp", "-r", "--reflink=auto", str(basis), str(paket)], check=True)
    else:
        shutil.copytree(basis, paket)


def hd_schreiben(ordner: Path, hd: dict) -> Path:
    """Write hd.json indented as UTF-8 (byte-identical to the packages built by the asset pipeline)."""
    p = Path(ordner) / "hd.json"
    p.write_bytes((json.dumps(hd, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
    return p


def periodisches_rauschen(rng, groesse: int, wellenlaenge: float) -> np.ndarray:
    """Tileable noise normalised to mean 0 and spread 1 (filtered FFT, wavelength in pixels)."""
    w = rng.standard_normal((groesse, groesse))
    f = np.fft.fftfreq(groesse)
    r2 = f[:, None] ** 2 + f[None, :] ** 2
    s = np.fft.ifft2(np.fft.fft2(w) * np.exp(-r2 * (np.pi * wellenlaenge) ** 2 / 2)).real
    return (s - s.mean()) / max(s.std(), 1e-9)


def quelle_vorhanden(asset: str) -> Path | None:
    for d in QUELLEN:
        if list((Path(d) / asset).glob("*_Color.jpg")):
            return Path(d) / asset
    return None


def quellen_laden(assets=tuple(CC0), ziel: Path | None = None, laden=None) -> list[Path]:
    """Download the CC0 sources from ambientCG (2K JPG, only those missing from QUELLEN) into `ziel` (default
    QUELLEN[0]). `laden(url) -> bytes` replaces the download (tests)."""
    import io
    import urllib.request
    import zipfile
    out = []
    for a in assets:
        da = quelle_vorhanden(a)
        if da:
            out.append(da)
            continue
        d = Path(ziel or QUELLEN[0]) / a
        d.mkdir(parents=True, exist_ok=True)
        url = QUELLE_URL.format(asset=a)
        if laden:
            daten = laden(url)
        else:
            # (ambientCG answers 403 without a browser user agent)
            anfrage = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (rfr boden)"})
            with netz.oeffnen(anfrage, timeout=120) as r:   # with fallback to the Windows root certificates
                daten = r.read()
        (d / f"{a}.zip").write_bytes(daten)
        with zipfile.ZipFile(io.BytesIO(daten)) as zf:
            zf.extractall(d)
        out.append(d)
    return out


def quellen_pruefsummen(assets=tuple(CC0)) -> dict:
    """SHA-256 of the maps read by the build (asset → map → checksum of the JPG file), from QUELLEN."""
    out = {}
    for a in assets:
        d = quelle_vorhanden(a)
        if d is None:
            continue
        out[a] = {k: hashlib.sha256(p.read_bytes()).hexdigest()
                  for k in KARTEN for p in sorted(d.glob(f"*_{k}.jpg"))[:1]}
    return out

# --- Materials --------------------------------------------------------------------------------------------------------
# farbe: mean (sRGB 0–255) after recolouring; kontrast: factor on the brightness spread of the source; bunt: share of
# the source's colour deviation that is kept (blades in different tones); relief: strength of the sunlight on the
# height; tiefe: source height in texels (steepness); ao: ambient occlusion exponent; kante: texture edge length.
MATERIALIEN = {
    "gras": {"quelle": "Grass005", "farbe": (124, 156, 64), "kontrast": 1.0, "bunt": 0.7, "relief": 0.55,
             "tiefe": 10.0, "ao": 0.8, "kante": 1024},
    "gras_dunkel": {"quelle": "Grass004", "farbe": (98, 126, 52), "kontrast": 1.0, "bunt": 0.6, "relief": 0.55,
                    "tiefe": 10.0, "ao": 0.8, "kante": 1024},
    "trocken": {"quelle": "Grass005", "farbe": (186, 170, 102), "kontrast": 1.2, "bunt": 0.4, "relief": 0.6,
                "tiefe": 10.0, "ao": 0.8, "kante": 1024},
    "erde": {"quelle": "Ground037", "farbe": (166, 136, 94), "kontrast": 1.0, "bunt": 0.5, "relief": 0.7,
             "tiefe": 14.0, "ao": 1.0, "kante": 1024},
    "klee": {"quelle": "Grass007", "farbe": (110, 148, 64), "kontrast": 1.0, "bunt": 0.6, "relief": 0.55,
             "tiefe": 10.0, "ao": 0.8, "kante": 1024},
}
# Mean shading of the game on meadows (height, variation with a yellowish dry tone; median of the grey probe at
# zoom 1): the material colours above are screen colours, the texture gets farbe / SPIEL_SCHATTEN.
SPIEL_SCHATTEN = (0.82, 0.80, 0.73)

# Per terrain type: lead of each material in noise standard deviations (fbm, 2–8 nodes). Area shares at strength s2
# (variety 0.5): meadow1 grass 57 %, dark 19, dry 17, soil 3, clover 5; flower meadow clover 62 %.
WIESENMISCHUNG = {
    "gl_meadow1": {"gras": 0.6, "gras_dunkel": 0.1, "trocken": 0.0, "erde": -0.4, "klee": -0.2},
    "gl_meadow2": {"gras": 0.1, "gras_dunkel": 0.6, "trocken": -0.1, "erde": -0.4, "klee": 0.0},
    "gl_meadow3": {"gras": 0.35, "gras_dunkel": -0.1, "trocken": 0.3, "erde": -0.15, "klee": -0.4},
    "gl_meadowFlowers": {"gras": 0.1, "gras_dunkel": -0.2, "trocken": -0.2, "erde": -0.5, "klee": 0.6},
}
BLUETEN = {"gl_meadowFlowers": 0.0035, "gl_meadow1": 0.0004}

# --- Further terrain types: materials with their own reference colour -------------------------------------------
# bezug: colour of the counterpart in the original texture (mean of the green or sandy texels, TEX5/6/7); the
# strength `farbe` blends between it and the target as for the meadows (s1: 60 % target). Without bezug, HEUTE_MITTEL
# applies.
LAND_MATERIALIEN = {
    # Sand: clean, without grain, soft ridges from the height; dry and wet (darker) in large, soft fields. Colour
    # matched against the game image: (190, 166, 122) appeared 8 % brighter, yellowish white and overexposed. No wind
    # ripples (`rippel`): uniformly oriented lines run across the beach regardless of the coast; directional
    # structures would require the shader to know the coast direction.
    "sand": {"quelle": "Ground080", "farbe": (182, 146, 96), "bezug": (195, 161, 128), "kontrast": 0.55, "bunt": 0.3,
             "relief": 0.6, "tiefe": 10.0, "ao": 0.3, "kante": 1024},
    "sand_feucht": {"quelle": "Ground080", "farbe": (166, 130, 86), "bezug": (195, 161, 128), "kontrast": 0.55,
                    "bunt": 0.3, "relief": 0.6, "tiefe": 10.0, "ao": 0.3, "kante": 1024},
    # sandy, dry soil of the steppe (darker and duller than the sand)
    "sand_erde": {"quelle": "Ground054", "farbe": (148, 130, 98), "bezug": (196, 162, 130), "kontrast": 0.7,
                  "bunt": 0.4, "relief": 0.5, "tiefe": 8.0, "ao": 0.6, "kante": 1024},
    # savanna grass: yellowish, semi-dry; steppe grass: straw-coloured (reference: mean of the original type, otherwise
    # the reference would pull towards the meadow green)
    "savannengras": {"quelle": "Grass005", "farbe": (156, 152, 80), "bezug": (142, 157, 65), "kontrast": 0.8,
                     "bunt": 0.5, "relief": 0.45, "tiefe": 10.0, "ao": 0.8, "kante": 1024},
    "steppengras": {"quelle": "Grass005", "farbe": (166, 154, 96), "bezug": (173, 161, 102), "kontrast": 0.85,
                    "bunt": 0.4, "relief": 0.5, "tiefe": 10.0, "ao": 0.8, "kante": 1024},
    # mountain meadow: cooler grass, moss and rock slabs with relief (counterpart: green or scree of the mountain meadow)
    "bergwiese_gras": {"quelle": "Grass005", "farbe": (106, 134, 80), "bezug": (90, 135, 19), "kontrast": 1.0,
                       "bunt": 0.6, "relief": 0.55, "tiefe": 10.0, "ao": 0.8, "kante": 1024},
    "moos": {"quelle": "Moss002", "farbe": (92, 116, 68), "bezug": (90, 135, 19), "kontrast": 0.9, "bunt": 0.5,
             "relief": 0.6, "tiefe": 8.0, "ao": 0.8, "kante": 1024},
    "fels": {"quelle": "Rock030", "farbe": (124, 118, 106), "bezug": (146, 133, 115), "kontrast": 0.7, "bunt": 0.25,
             "relief": 0.9, "tiefe": 24.0, "ao": 1.0, "kante": 1024},
    # mountain materials gebirge_1–4 (Rock030): see GEBIRGE_ORIG and _gebirge_farbe below
    # Wasteland (volcanic): lapilli, ash soil, reddish earth, sparse grey grass, light sand.
    # Target colours are warm (R/B ≈ 1.3 like the original): neutral greys appeared about 8 levels bluer in game
    "lapilli": {"quelle": "Gravel043", "farbe": (84, 80, 66), "bezug": (87, 86, 78), "kontrast": 0.7, "bunt": 0.2,
                "relief": 0.6, "tiefe": 10.0, "ao": 0.8, "kante": 1024},
    "asche_erde": {"quelle": "Ground036", "farbe": (98, 92, 74), "bezug": (93, 93, 81), "kontrast": 0.7, "bunt": 0.3,
                   "relief": 0.5, "tiefe": 8.0, "ao": 0.7, "kante": 1024},
    "rote_erde": {"quelle": "Ground039", "farbe": (124, 103, 82), "bezug": (118, 106, 87), "kontrast": 0.7,
                  "bunt": 0.3, "relief": 0.5, "tiefe": 8.0, "ao": 0.7, "kante": 1024},
    "oed_gras": {"quelle": "Grass005", "farbe": (112, 108, 78), "bezug": (106, 99, 81), "kontrast": 0.85, "bunt": 0.4,
                 "relief": 0.5, "tiefe": 10.0, "ao": 0.8, "kante": 1024},
    "oed_sand": {"quelle": "Ground080", "farbe": (140, 112, 86), "bezug": (158, 127, 104), "kontrast": 0.45,
                 "bunt": 0.3, "relief": 0.35, "tiefe": 6.0, "ao": 0.3, "kante": 1024},
    # Wasteland beach and desert like the greenland beach: relief, dry and wet in large, soft fields, no wind
    # ripples. Matched in game against the original (fine contrast 3.4 vs. 8.2, luma +6, G−B −2 before): slightly
    # darker (luma −4), less pink (R−G −4), more yellow (G−B +4), fine contrast 4.2
    "oed_strand": {"quelle": "Ground080", "farbe": (129, 108, 75), "bezug": (158, 127, 104), "kontrast": 0.55,
                   "bunt": 0.3, "relief": 0.6, "tiefe": 10.0, "ao": 0.3, "kante": 1024},
    "oed_strand_feucht": {"quelle": "Ground080", "farbe": (114, 94, 64), "bezug": (158, 127, 104), "kontrast": 0.55,
                          "bunt": 0.3, "relief": 0.6, "tiefe": 10.0, "ao": 0.3, "kante": 1024},
    # Winter: snow (clean), tundra soil, tundra moss, pale grass, taiga needle litter. As in the original (TEX7) the
    # patches stay close to the brightness of the snow (translucent, frosted): dark soil on white snow produced large,
    # high-contrast patches in game (luma soil/snow 0.6 instead of ~0.85). Matched per scene against the original.
    "schnee": {"quelle": "Snow004", "farbe": (156, 166, 192), "bezug": (163, 175, 206), "kontrast": 0.6, "bunt": 0.2,
               "relief": 0.5, "tiefe": 8.0, "ao": 0.3, "kante": 1024},
    "tundra_erde": {"quelle": "Ground036", "farbe": (146, 136, 122), "bezug": (170, 160, 140), "kontrast": 0.45,
                    "bunt": 0.3, "relief": 0.5, "tiefe": 8.0, "ao": 0.4, "kante": 1024},
    "tundra_moos": {"quelle": "Moss002", "farbe": (112, 126, 80), "bezug": (113, 157, 30), "kontrast": 0.5,
                    "bunt": 0.4, "relief": 0.5, "tiefe": 8.0, "ao": 0.7, "kante": 1024},
    "tundra_gras": {"quelle": "Grass005", "farbe": (144, 144, 120), "bezug": (170, 172, 154), "kontrast": 0.5,
                    "bunt": 0.3, "relief": 0.4, "tiefe": 10.0, "ao": 0.7, "kante": 1024},
    "nadelstreu": {"quelle": "Ground082S", "farbe": (130, 118, 104), "bezug": (178, 169, 151), "kontrast": 0.5,
                   "bunt": 0.4, "relief": 0.5, "tiefe": 8.0, "ao": 0.4, "kante": 1024},
}
# Per terrain type: landscape, lead per material (as in WIESENMISCHUNG), blossoms.
# Original shares (TEX5): savanna 63 % light green + 37 % sand, steppe 28 % green + 72 % sand, mountain meadow 24 %
# green + 76 % scree, desert sand only. Targets: steppe drier, savanna more yellow, mountain meadow cooler.
# Mixed types (savanna, steppe, mountain meadow) blend finely (tufts and bare spots of 0.25–2 nodes, like the
# original) rather than in large patches: large patches of 2–8 nodes look restless.
FEIN = ((2, 0.35), (1, 0.3), (0.5, 0.2), (0.25, 0.15))
# Winter is even finer (patches of 0.1–0.5 nodes like the speckles of the original), plus a weak large wave so the
# snow share varies slightly across the area; with FEIN winter showed a camouflage pattern of soil and snow
WINTER_FEIN = ((4, 0.12), (0.5, 0.38), (0.25, 0.3), (0.125, 0.2))
ARTEN = {
    **{a: {"landschaft": "gruen", "mischung": WIESENMISCHUNG[a]} for a in WIESEN},
    "gl_savannah": {"landschaft": "gruen", "mischung": {"savannengras": 0.3, "steppengras": -0.05, "sand_erde": -0.05},
                    "wellen": FEIN, "vielfalt": 0.6},
    "gl_steppe": {"landschaft": "gruen", "mischung": {"sand_erde": 0.25, "steppengras": 0.15, "savannengras": -0.25},
                  "wellen": FEIN, "vielfalt": 0.6},
    # desert and beach: dry and wet sand in large, soft fields, sandy soil only rarely
    "gl_desert1": {"landschaft": "gruen", "mischung": {"sand": 0.3, "sand_feucht": 0.0, "sand_erde": -0.5},
                   "wellen": ((8, 0.5), (4, 0.3), (2, 0.2))},
    "gl_desert2": {"landschaft": "gruen", "mischung": {"sand": 0.3, "sand_feucht": 0.0, "sand_erde": -0.5},
                   "wellen": ((8, 0.5), (4, 0.3), (2, 0.2))},
    "gl_mountainMeadow": {"landschaft": "gruen", "mischung": {"bergwiese_gras": 0.2, "fels": 0.12, "moos": -0.2},
                          "wellen": FEIN, "vielfalt": 0.6},
    # wasteland: pastures grey-brown from ash, lapilli, reddish soil and sparse grass; desert light sand without
    # black patches; wl_alpPasture (cobblestone ground at the lava) uses its own method below
    "wl_pasture1": {"landschaft": "oed", "mischung": {"asche_erde": 0.2, "lapilli": 0.1, "oed_gras": 0.0},
                    "wellen": FEIN, "vielfalt": 0.5},
    "wl_pasture2": {"landschaft": "oed", "mischung": {"asche_erde": 0.15, "oed_gras": 0.15, "rote_erde": -0.1,
                                                     "lapilli": -0.05}, "wellen": FEIN, "vielfalt": 0.5},
    "wl_pasture3": {"landschaft": "oed", "mischung": {"rote_erde": 0.15, "oed_gras": 0.1, "asche_erde": 0.0},
                    "wellen": FEIN, "vielfalt": 0.5},
    "wl_flowerPasture": {"landschaft": "oed", "mischung": {"oed_gras": 0.2, "asche_erde": 0.05, "rote_erde": -0.1},
                         "wellen": FEIN, "vielfalt": 0.5},
    "wl_dSteppe": {"landschaft": "oed", "mischung": {"lapilli": 0.3, "asche_erde": 0.0, "oed_gras": -0.2},
                   "wellen": FEIN, "vielfalt": 0.5},
    "wl_lSteppe": {"landschaft": "oed", "mischung": {"rote_erde": 0.2, "oed_sand": 0.0, "oed_gras": -0.1},
                   "wellen": FEIN, "vielfalt": 0.5},
    # desert and beach as in greenland: dry and wet sand in large, soft fields, without dark patches
    "wl_wasteland1": {"landschaft": "oed", "mischung": {"oed_strand": 0.3, "oed_strand_feucht": 0.0},
                      "wellen": ((8, 0.5), (4, 0.3), (2, 0.2))},
    "wl_wasteland2": {"landschaft": "oed", "mischung": {"oed_strand": 0.3, "oed_strand_feucht": 0.0},
                      "wellen": ((8, 0.5), (4, 0.3), (2, 0.2))},
    # winter: tundras as snow with soil, moss and grass in the shares of the original (TEX7); ww_snow (snow shader)
    # and ice (ice material) stay
    "ww_tundra1": {"landschaft": "winter", "mischung": {"tundra_erde": 0.0, "schnee": 0.15}, "wellen": WINTER_FEIN,
                   "vielfalt": 0.6},
    "ww_tundra2": {"landschaft": "winter", "mischung": {"tundra_gras": 0.3, "schnee": -0.1, "tundra_moos": -0.3},
                   "wellen": WINTER_FEIN, "vielfalt": 0.6},
    "ww_tundra3": {"landschaft": "winter", "mischung": {"schnee": 0.2, "tundra_moos": 0.0}, "wellen": WINTER_FEIN,
                   "vielfalt": 0.6},
    "ww_tundra4": {"landschaft": "winter", "mischung": {"tundra_moos": 0.05, "tundra_erde": 0.0, "schnee": 0.12},
                   "wellen": WINTER_FEIN, "vielfalt": 0.6},
    "ww_tundraFlower": {"landschaft": "winter", "mischung": {"schnee": 0.18, "tundra_erde": 0.0}, "wellen": WINTER_FEIN,
                        "vielfalt": 0.6},
    "ww_taiga": {"landschaft": "winter", "mischung": {"schnee": 0.2, "tundra_erde": 0.0, "nadelstreu": -0.2}, "wellen": WINTER_FEIN,
                 "vielfalt": 0.6},
    # cobblestone ground at the lava: own method (steinkachel, STEINARTEN), no material blend; listed last so the
    # seeds of the other types (3000 + index) stay unchanged
    "wl_alpPasture": {"landschaft": "oed", "verfahren": "steine"},
}
# blossoms of the other flower types: type → (material, density)
LAND_BLUETEN = {"wl_flowerPasture": ("oed_gras", 0.0025), "ww_tundraFlower": ("tundra_erde", 0.0025)}
# Packages (pure terrain packages): strength, landscape, title. v1 tile 2048² at 168 px/node (12.2 nodes, detail
# factor 3; 4096² at 224 would need 89 MB VRAM per type including mipmaps, 2048² needs 22 MB).
PAKETE = {"boden2-gruen": {"staerke": "s1", "landschaft": "gruen", "titel": "Boden 2 Grünland"},
          "boden2-oed": {"staerke": "s1", "landschaft": "oed", "titel": "Boden 2 Ödland"},
          "boden2-winter": {"staerke": "s1", "landschaft": "winter", "titel": "Boden 2 Winter"},
          # all landscapes in one package (the fork loads only the types of the map's landscape)
          "boden2": {"staerke": "s1", "landschaft": ("gruen", "oed", "winter"), "titel": "Boden 2"}}
V1_KACHEL = 2048
V1_PX_PRO_KNOTEN = 168

# Preview strengths: noise amplitude of the blend (variety), edge width of the height blend, share of the new colour
# against the previous mean (1 = full target colour), factor on contrast and relief.
STAERKEN = {
    "s1": {"vielfalt": 0.3, "kante": 0.10, "farbe": 0.6, "kontrast": 0.75, "relief": 0.7},
    "s2": {"vielfalt": 0.5, "kante": 0.08, "farbe": 0.85, "kontrast": 1.0, "relief": 1.0},
    "s3": {"vielfalt": 0.75, "kante": 0.05, "farbe": 1.0, "kontrast": 1.25, "relief": 1.3},
}
HEUTE_MITTEL = (92, 135, 18)  # mean of the previous gl_meadow1–3 textures

# --- Calm lawn --------------------------------------------------------------------------------------------------------
# Reduces the pebbly look of the greenland meadows while keeping their structure. Three variants, only for the
# greenland meadow materials (RUHE_MATERIALIEN; wasteland, winter, savanna, steppe and mountain meadow stay unchanged).
# Factors (…_f) multiply the material parameters.
#   a: softened relief (light keeps its direction, but no round shaded side per tuft)
#   b: like a, plus part of the brightness structure turned into hue at equal brightness (`farbstruktur`)
#   c: painted grass strokes (`striche`) instead of the photo: oriented, laid out at screen size, with dense and calm
#      fields; the photo only provides the large colour patches
RUHE_MATERIALIEN = ("gras", "gras_dunkel", "trocken", "klee")
RUHE = {
    "a": {"relief_f": 0.65, "ao_f": 0.7, "tiefe_f": 0.7},
    "b": {"relief_f": 0.65, "ao_f": 0.7, "tiefe_f": 0.7, "kontrast_f": 0.8, "bunt_f": 1.0, "farbstruktur": 0.6},
    "c": {"relief_f": 0.0, "ao_f": 0.0, "kontrast_f": 0.6, "bunt_f": 0.8,
          "striche": {"breite": 2.3, "laenge": (11.0, 24.0), "dichte": 3.4, "luma": 0.19, "farbton": 0.13,
                      "grund": 0.86, "feld": (300.0, 760.0), "tiefenlicht": 0.07}},
}
# c2: c also on the other grass-like greenland materials (savanna, steppe, mountain meadow; source also Grass005);
# rock, sand, soil and moss stay photo-based
RUHE["c2"] = {**RUHE["c"], "materialien": RUHE_MATERIALIEN + ("savannengras", "steppengras", "bergwiese_gras")}
# hue axis without brightness component: positive yellow-green, negative blue-green
HUE = np.array([0.55, 0.35, -1.0])
HUE = HUE - (HUE @ LUMA) / (LUMA @ LUMA) * LUMA
HUE /= np.linalg.norm(HUE)


def _quelle(asset: str, karte: str) -> np.ndarray:
    for d in QUELLEN:
        for p in (d / asset).glob(f"*_{karte}.jpg"):
            im = Image.open(p)
            return np.asarray(im.convert("RGB" if karte == "Color" else "L"), np.float64) / 255.0
    raise FileNotFoundError(f"{asset} {karte}: CC0 source missing, download it with quellen_laden first")


def _box(a: np.ndarray, k: int) -> np.ndarray:
    h, w = a.shape[:2]
    return a.reshape(h // k, k, w // k, k, *a.shape[2:]).mean((1, 3))


def _gradient(h: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Central differences, tileable (x to the right, y down = forward)."""
    gx = 0.5 * (np.roll(h, -1, 1) - np.roll(h, 1, 1))
    gy = 0.5 * (np.roll(h, -1, 0) - np.roll(h, 1, 0))
    return gx, gy


def _tiefpass(a: np.ndarray, sigma: float) -> np.ndarray:
    """Gaussian low-pass of a tileable area (H×W[×C]) via FFT."""
    h, w = a.shape[:2]
    fy, fx = np.fft.fftfreq(h)[:, None], np.fft.fftfreq(w)[None, :]
    k = np.exp(-2 * (np.pi * sigma) ** 2 * (fx ** 2 + fy ** 2))
    if a.ndim == 2:
        return np.fft.ifft2(np.fft.fft2(a) * k).real
    return np.stack([np.fft.ifft2(np.fft.fft2(a[..., c]) * k).real for c in range(a.shape[2])], -1)


def _feld(rng, kante: int, welle: float) -> np.ndarray:
    """Tileable noise field, mean 0, spread 1, wavelength about `welle` texels."""
    f = _tiefpass(rng.standard_normal((kante, kante)), welle / 5.0)
    return (f - f.mean()) / f.std()


def striche(name: str, farbe: np.ndarray, hoehe: np.ndarray, par: dict) -> tuple[np.ndarray, np.ndarray]:
    """Painted grass strokes (variant c) instead of the photo.

    Of `farbe` (result of the recolouring) only the mean colour and large patches (low-pass) are kept; the structure
    comes from blades: oriented (slightly tilted), dark at the root and bright at the tip, left half brighter (sun from
    the left), brightness and hue slightly varied per blade. Blades are drawn in screen proportions and stretched by √3
    in y (the ground appears compressed by 1/√3, otherwise they would look like spots). A coarse field makes blades
    longer, denser and more contrasting (dense tufts) or shorter, sparser and paler (calm lawn). Tileable (blades
    crossing the border are drawn again with an offset)."""
    from PIL import ImageDraw
    import zlib
    kante = farbe.shape[0]
    rng = np.random.default_rng(zlib.crc32(name.encode()))
    mittel = farbe.reshape(-1, 3).mean(0)
    grob = _tiefpass(farbe, 7.0)
    feld = _feld(rng, kante, par["feld"][0]) * 0.65 + _feld(rng, kante, par["feld"][1]) * 0.35
    feld /= feld.std()
    ss = 2
    flaeche = kante * kante
    ystr = GROUND_Y_SCALE
    # number of blades: target coverage of `dichte` layers
    l0, l1 = par["laenge"]
    mlen = 0.5 * (l0 + l1)
    n = int(par["dichte"] * flaeche / (mlen * par["breite"] * ystr * 0.6))
    bx = rng.random(n * 2) * kante
    by = rng.random(n * 2) * kante
    fx = feld[by.astype(int), bx.astype(int)]
    keep = rng.random(n * 2) < 1 / (1 + np.exp(-0.9 * fx)) * 1.1  # dense fields keep more blades
    bx, by, fx = bx[keep][:n], by[keep][:n], fx[keep][:n]
    n = len(bx)
    order = np.argsort(by)  # back (top) first, front overdraws
    bx, by, fx = bx[order], by[order], fx[order]
    ls = np.clip(0.5 + 0.35 * fx, 0.0, 1.0)  # length/contrast per field value 0..1
    laenge = (l0 + (l1 - l0) * ls) * (0.8 + 0.4 * rng.random(n))
    breite = par["breite"] * (0.8 + 0.4 * rng.random(n))
    lean = np.deg2rad(rng.normal(8.0, 14.0, n))  # tilt against the vertical, slightly to the right on average
    bend = rng.normal(0.0, 0.25, n)
    kont = 0.35 + 0.65 * ls
    lj = rng.normal(0.0, par["luma"], n) * kont
    hj = rng.normal(0.0, par["farbton"], n) * kont
    hc = rng.random(n)
    # ground: darker, calm blend colour
    canvas = Image.fromarray(np.clip(np.round(grob * par["grund"] / grob.reshape(-1, 3).mean(0) * mittel * 255), 0, 255)
                             .astype(np.uint8), "RGB").resize((kante * ss, kante * ss), Image.BILINEAR)
    hcan = Image.new("L", (kante * ss, kante * ss), 0)
    d, dh = ImageDraw.Draw(canvas), ImageDraw.Draw(hcan)
    ts = (0.0, 0.34, 0.68, 1.0)
    W = kante * ss
    geom, jobs = [], []
    for i in range(n):
        x0, y0 = bx[i] * ss, by[i] * ss
        L, w = laenge[i] * ss, breite[i] * ss
        dx, dy = np.sin(lean[i]), -np.cos(lean[i]) * ystr
        pts = []
        for t in ts:
            hw = 0.5 * w * (1 - 0.92 * t ** 1.4)
            pts.append((x0 + L * (t * dx + bend[i] * 0.35 * t * t), y0 + L * t * dy, hw))
        geom.append(pts)
        xs, ys = [q[0] for q in pts], [q[1] for q in pts]
        for ox in (-W, 0, W):
            for oy in (-W, 0, W):
                if min(xs) + ox < W + 4 and max(xs) + ox > -4 and min(ys) + oy < W + 4 and max(ys) + oy > -4:
                    jobs.append((y0 + oy, i, ox, oy))
    jobs.sort()  # painter's order by the unwrapped y position of the root: back first, also across the tile border
    for _, i, ox, oy in jobs:
        pts = geom[i]
        basis = np.clip(mittel * (1 + lj[i]) + hj[i] * HUE * mittel.mean(), 0, 1)
        for k in range(3):
            tm = 0.5 * (ts[k] + ts[k + 1])
            ton = 0.72 + 0.42 * tm
            (ax, ay, aw), (bxx, byy, bw) = pts[k], pts[k + 1]
            hv = int(40 + 215 * tm * (0.5 + 0.5 * ls[i]))
            for sg in (1.0, -1.0):  # left half (+1) brighter: sun from the left
                f = basis * (ton * (1 + par["tiefenlicht"] * sg))
                col = tuple(int(c) for c in np.clip(np.round(f * 255), 0, 255))
                pp = [(ax + ox, ay + oy), (bxx + ox, byy + oy), (bxx - sg * bw + ox, byy + oy),
                      (ax - sg * aw + ox, ay + oy)]
                d.polygon(pp, fill=col)
                dh.polygon(pp, fill=hv)
    out = np.asarray(canvas.reduce(ss), np.float64) / 255.0
    hout = np.asarray(hcan.reduce(ss), np.float64) / 255.0
    # mean colour as in the recolouring (colour stays, only the structure changes)
    out *= mittel / out.reshape(-1, 3).mean(0)
    return np.clip(out, 0, 1), hout


def rippel(kante: int, zyklen: tuple[int, int], seed: int) -> np.ndarray:
    """Tileable wind ripples as height 0–1: waves across the wind (integer cycles per tile in x and y, so they tile),
    phase bent by two noise octaves, gentle windward rise and steep leeward drop, height varying in large, soft fields
    (ripples fade out)."""
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:kante, 0:kante].astype(np.float32) / kante
    phase = (zyklen[0] * x + zyklen[1] * y + 0.9 * periodisches_rauschen(rng, kante, kante / 3)
             + 0.15 * periodisches_rauschen(rng, kante, kante / 10)) % 1.0
    h = np.where(phase < 0.75, phase / 0.75, (1 - phase) / 0.25)
    h = h * h * (3 - 2 * h)
    feld = np.clip(0.45 + 0.55 * periodisches_rauschen(rng, kante, kante / 4), 0, 1)
    return (h * feld).astype(np.float64)


def material(name: str, staerke: dict | None = None, variante: str | None = None) -> dict:
    """Material as colour (linear sRGB 0–1, lit) and height (0–1), edge par['kante'], tileable.
    `variante`: calm lawn (RUHE), applies only to RUHE_MATERIALIEN."""
    par = {**MATERIALIEN, **LAND_MATERIALIEN}[name]
    var = RUHE[variante] if variante in RUHE and name in RUHE[variante].get("materialien", RUHE_MATERIALIEN) else None
    if var:
        par = {**par, "relief": par["relief"] * var.get("relief_f", 1.0), "ao": par["ao"] * var.get("ao_f", 1.0),
               "tiefe": par["tiefe"] * var.get("tiefe_f", 1.0), "kontrast": par["kontrast"] * var.get("kontrast_f", 1.0),
               "bunt": par["bunt"] * var.get("bunt_f", 1.0)}
    st = staerke or STAERKEN["s2"]
    farbe = _quelle(par["quelle"], "Color")
    hoehe = _quelle(par["quelle"], "Displacement")
    try:
        ao = _quelle(par["quelle"], "AmbientOcclusion")
    except FileNotFoundError:
        ao = np.ones_like(hoehe)
    k = farbe.shape[0] // par["kante"]
    farbe, hoehe, ao = _box(farbe, k), _box(hoehe, k), _box(ao, k)
    if "rippel" in par:  # (cycles x, cycles y, share of the height)
        zx, zy, anteil = par["rippel"]
        hoehe = (1 - anteil) * hoehe + anteil * rippel(hoehe.shape[0], (zx, zy), 11)
    # recolour: brightness multiplicative around the target colour (hue stays), source colour deviation partially
    luma = farbe @ LUMA
    dl = luma - luma.mean()
    dc = (farbe - farbe.reshape(-1, 3).mean(0)) - dl[..., None]
    heute = np.array(par.get("bezug", HEUTE_MITTEL)) / 255.0
    ziel = heute + st["farbe"] * (np.array(par["farbe"]) / 255.0 / np.array(SPIEL_SCHATTEN) - heute)
    kontrast = par["kontrast"] * st["kontrast"]
    neu = ziel * (1 + kontrast * dl / max(luma.mean(), 1e-6))[..., None] + par["bunt"] * dc
    if var and var.get("farbstruktur"):  # structure as hue at equal brightness (yellow-green vs. blue-green)
        neu = neu + var["farbstruktur"] * dl[..., None] * HUE
    # relief: normal from the height (depth in texels of the downscaled texture), Lambert with the sun, normalised to
    # the flat surface (mean 1); AO as micro shadow
    tiefe = par["tiefe"] / k * 4
    gx, gy = _gradient(hoehe * tiefe)
    n = np.stack([-gx, -gy, np.ones_like(gx)], -1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    sonne = SUN_LIGHT / np.linalg.norm(SUN_LIGHT)
    licht = np.clip(n @ sonne, 0, None) / sonne[2]
    licht /= licht.mean()
    r = par["relief"] * st["relief"]
    neu = neu * (1 + r * (licht - 1))[..., None] * (ao ** (par["ao"] * st["relief"]))[..., None]
    if "lichter" in par:  # compress highlights softly (knee, share 0–1): light sand without blowing out under the look
        knie, anteil = par["lichter"]
        lm = np.clip(neu @ LUMA, 1e-6, None)
        ueber = np.clip(lm - knie, 0, None)
        neu = neu * ((lm - anteil * ueber + anteil * ueber / (1 + ueber / max(1 - knie, 1e-6))) / lm)[..., None]
    if var and var.get("striche"):
        k0 = min(1.0, {**MATERIALIEN, **LAND_MATERIALIEN}[name]["kontrast"])  # paler materials: less spread
        sp = {**var["striche"], "luma": var["striche"]["luma"] * k0, "farbton": var["striche"]["farbton"] * k0}
        neu, hoehe = striche(name, neu, hoehe, sp)
    if var:  # mean colour unchanged: the variants change the structure, not the colour
        ref = material(name, staerke)["farbe"].reshape(-1, 3).mean(0)
        neu = neu * (ref / np.clip(neu.reshape(-1, 3).mean(0), 1e-6, None))
    return {"name": name, "farbe": np.clip(neu, 0, 1), "hoehe": (hoehe - hoehe.min()) / max(np.ptp(hoehe), 1e-6)}


def blueten(m: dict, dichte: float, seed: int) -> dict:
    """Blossoms (2–3 texels, yellow/white/violet) as raised dots with a shaded side, tileable."""
    rng = np.random.default_rng(seed)
    f, h = m["farbe"].copy(), m["hoehe"].copy()
    kante = f.shape[0]
    n = int(dichte * kante * kante)
    farben = np.array([[236, 214, 90], [238, 236, 225], [176, 120, 205], [228, 150, 70]]) / 255.0
    y, x = rng.integers(0, kante, n), rng.integers(0, kante, n)
    c = farben[rng.integers(0, len(farben), n)]
    for dy, dx, g in ((0, 0, 1.0), (0, 1, 0.75), (1, 0, 0.75), (1, 1, 0.5)):
        yy, xx = (y + dy) % kante, (x + dx) % kante
        f[yy, xx] = f[yy, xx] * (1 - 0.9 * g) + c * 0.9 * g
        h[yy, xx] = np.maximum(h[yy, xx], 0.9)
    # shadow at the lower right of the blossom (sun from front left: shadow to the back right, short on the ground)
    yy, xx = (y - 1) % kante, (x + 2) % kante
    f[yy, xx] *= 0.7
    return {**m, "farbe": f, "hoehe": h}


def mips(a: np.ndarray) -> list[np.ndarray]:
    out = [a]
    while out[-1].shape[0] > 4:
        out.append(_box(out[-1], 2))
    return out


# --- Sampling in world coordinates (as in HdGround.glsl, grid with random offset) ----------------------------------

def _hash(x: np.ndarray, y: np.ndarray, s: float) -> np.ndarray:
    p = np.stack([x * 0.1031 + s * 0.37, y * 0.1031, x * 0.1031 + s * 0.11], -1) % 1.0
    p = p + (p * (p[..., [1, 2, 0]] + 33.33)).sum(-1, keepdims=True)
    p %= 1.0
    return ((p[..., 0] + p[..., 1]) * p[..., 2]) % 1.0


def _bilinear(tex: np.ndarray, u: np.ndarray, v: np.ndarray) -> np.ndarray:
    n = tex.shape[0]
    x, y = u * n - 0.5, v * n - 0.5
    x0, y0 = np.floor(x).astype(np.int64), np.floor(y).astype(np.int64)
    fx, fy = (x - x0)[..., None], (y - y0)[..., None]
    t = tex if tex.ndim == 3 else tex[..., None]
    x0, y0, x1, y1 = x0 % n, y0 % n, (x0 + 1) % n, (y0 + 1) % n
    r = (t[y0, x0] * (1 - fx) + t[y0, x1] * fx) * (1 - fy) + (t[y1, x0] * (1 - fx) + t[y1, x1] * fx) * fy
    return r if tex.ndim == 3 else r[..., 0]


def _trilinear(pyr: list[np.ndarray], u, v, stufe: float) -> np.ndarray:
    s = float(np.clip(stufe, 0, len(pyr) - 1))
    a = int(np.floor(s))
    b = min(a + 1, len(pyr) - 1)
    t = s - a
    ra = _bilinear(pyr[a], u, v)
    return ra if t < 1e-3 or a == b else ra * (1 - t) + _bilinear(pyr[b], u, v) * t


def abtasten(pyr: list[np.ndarray], gx: np.ndarray, gy: np.ndarray, zoom: float, seed: float,
             mittel: np.ndarray) -> np.ndarray:
    """Texture in ground coordinates (x, y · GROUND_Y_SCALE) with anti-tiling: three samples with a random offset per
    corner of a triangle grid (cell = half a tile), weights^3, blended around the mean preserving variance."""
    kante = pyr[0].shape[0]
    tile = kante / PX_PRO_KNOTEN * NODE_DX
    u, v = gx / tile, gy / tile
    zelle = 0.5 * tile
    sy = zelle * np.sqrt(3) / 2
    cy = gy / sy
    cx = gx / zelle - 0.5 * cy
    bx, by = np.floor(cx), np.floor(cy)
    fx, fy = cx - bx, cy - by
    oben = fx + fy > 1
    w0 = np.where(oben, fx + fy - 1, 1 - fx - fy)
    w1 = np.where(oben, 1 - fy, fx)
    w2 = np.where(oben, 1 - fx, fy)
    ecken = [(np.where(oben, bx + 1, bx), np.where(oben, by + 1, by)), (bx + 1, by), (bx, by + 1)]
    gew = np.stack([w0, w1, w2], -1) ** 3
    gew /= np.maximum(gew.sum(-1, keepdims=True), 1e-6)
    # mip level: texels per image pixel (mean of x and the foreshortened y direction, roughly like anisotropic filtering)
    stufe = np.log2(PX_PRO_KNOTEN / NODE_DX / zoom * 1.25)
    farbig = pyr[0].ndim == 3
    out = 0.0
    for i, (ex, ey) in enumerate(ecken):
        ou, ov = _hash(ex, ey, seed + 5), _hash(ex + 17.0, ey + 3.0, seed + 41)
        s = _trilinear(pyr, (u + ou) % 1.0, (v + ov) % 1.0, stufe)
        w = gew[..., i:i + 1] if farbig else gew[..., i]
        out = out + w * (s - mittel)
    norm = np.sqrt((gew ** 2).sum(-1))
    return mittel + out / (norm[..., None] if farbig else norm)


def wertrauschen(gx: np.ndarray, gy: np.ndarray, wellenlaenge_px: float, seed: float) -> np.ndarray:
    """Smooth value noise in ground coordinates, mean 0, about −1..1."""
    x, y = gx / wellenlaenge_px, gy / wellenlaenge_px
    x0, y0 = np.floor(x), np.floor(y)
    fx, fy = x - x0, y - y0
    fx, fy = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy)
    h = lambda a, b: _hash(a, b, seed)  # noqa: E731
    v = (h(x0, y0) * (1 - fx) + h(x0 + 1, y0) * fx) * (1 - fy) + (h(x0, y0 + 1) * (1 - fx) + h(x0 + 1, y0 + 1) * fx) * fy
    return 2 * v - 1


def fbm(gx, gy, seed: float, knoten=(8.0, 4.0, 2.0)) -> np.ndarray:
    gew = (0.55, 0.3, 0.15)
    roh = sum(g * wertrauschen(gx, gy, k * NODE_DX, seed + 13 * i) for i, (k, g) in enumerate(zip(knoten, gew))) / 0.75
    # normalise to mean 0 and spread 1 (measured over 1500 × 1500 nodes; the hash is not perfectly uniform)
    return (roh + 0.30) / 0.34


# --- Terrain of one meadow type -----------------------------------------------------------------------------------

class Satz:
    """All materials of one strength with mip pyramids (colour and height)."""

    def __init__(self, staerke: str = "s2"):
        self.staerke = staerke
        st = STAERKEN[staerke]
        self.mat = {n: material(n, st) for n in MATERIALIEN}
        self.mat_bluete = {art: blueten(self.mat["klee"] if art == "gl_meadowFlowers" else self.mat["gras"], d, 7 + i)
                           for i, (art, d) in enumerate(BLUETEN.items())}
        self.pyr = {}
        for n, m in list(self.mat.items()) + [(f"{n}@bluete", m) for n, m in self.mat_bluete.items()]:
            self.pyr[n] = (mips(m["farbe"]), mips(m["hoehe"]), m["farbe"].reshape(-1, 3).mean(0), m["hoehe"].mean())

    def boden(self, art: str, gx: np.ndarray, gy: np.ndarray, zoom: float) -> np.ndarray:
        st = STAERKEN[self.staerke]
        namen = list(MATERIALIEN)
        werte, farben = [], []
        for i, n in enumerate(namen):
            key = n
            if art in BLUETEN and n == ("klee" if art == "gl_meadowFlowers" else "gras"):
                key = f"{art}@bluete"
            pf, ph, mf, mh = self.pyr[key]
            seed = 3.0 + 7 * i
            h = abtasten(ph, gx, gy, zoom, seed, mh)
            farben.append(abtasten(pf, gx, gy, zoom, seed, mf))
            werte.append(WIESENMISCHUNG[art][n] + st["vielfalt"] * fbm(gx, gy, 100 + 31 * i) + 0.35 * (h - mh))
        werte = np.stack(werte, -1)
        w = np.clip(werte - werte.max(-1, keepdims=True) + st["kante"], 0, None)
        w /= w.sum(-1, keepdims=True)
        return np.einsum("...m,m...c->...c", w, np.stack(farben, 0))


# --- Preview on game frames ---------------------------------------------------------------------------------------

def _laden(p: Path) -> np.ndarray:
    return np.asarray(Image.open(p).convert("RGB"), np.float64) / 255.0


def zerlegen(ordner: Path, ansicht: str) -> dict:
    """Probe captures black/grey/code of one view → base B, shading S (per channel, times meadow share) and the share
    f_k of each meadow type."""
    b = _laden(ordner / f"bt2-schwarz-{ansicht}.png")
    g = _laden(ordner / f"bt2-grau-{ansicht}.png")
    c = _laden(ordner / f"bt2-code-{ansicht}.png")
    s = (g - b) / SONDE_GRAU
    gesamt = np.clip(g - b, 0, None)
    f = np.zeros(b.shape[:2] + (4,))
    for k in range(3):
        f[..., k] = np.where(gesamt[..., k] > 2 / 255, np.clip((c - b)[..., k] / np.maximum(gesamt[..., k], 1e-6), 0, 1), 0)
    f[..., 3] = np.clip(1 - f[..., :3].sum(-1), 0, 1)
    return {"basis": b, "schatten": np.clip(s, 0, None), "anteil": f, "wiese": (gesamt.sum(-1) > 6 / 255)}


def weltkoordinaten(shape, zoom: float, offset=(1964, 1064)) -> tuple[np.ndarray, np.ndarray]:
    h, w = shape[:2]
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float64) + 0.5
    wx = offset[0] + w / 2 + (xs - w / 2) / zoom
    wy = offset[1] + h / 2 + (ys - h / 2) / zoom
    return wx, wy * GROUND_Y_SCALE


def zusammensetzen(z: dict, satz: Satz, zoom: float, offset) -> np.ndarray:
    gx, gy = weltkoordinaten(z["basis"].shape, zoom, offset)
    farbe = np.zeros_like(z["basis"])
    for k, art in enumerate(WIESEN):
        m = z["anteil"][..., k] > 1e-3
        if not m.any():
            continue
        farbe[m] += z["anteil"][m, k][:, None] * satz.boden(art, gx[m], gy[m], zoom)
    return np.clip(z["basis"] + z["schatten"] * farbe, 0, 1)


def sha(*teile) -> str:
    return hashlib.sha256(json.dumps(teile, sort_keys=True).encode()).hexdigest()


KACHEL = 4096  # 18 nodes at 224 px/node: patches of 2–8 nodes fit several times
ZELLE = 512  # anti-tiling when pre-blending: cell of 2.3 nodes, one integer offset per corner
TITEL = {"s1": "Boden 2 schwach", "s2": "Boden 2 mittel", "s3": "Boden 2 stark"}


WIESEN_OKTAVEN = ((8, 0.5), (4, 0.27), (2, 0.13), (1, 0.07), (0.5, 0.04))


def _periodisches_fbm(rng, kante: int, pkn: float = PX_PRO_KNOTEN, oktaven=WIESEN_OKTAVEN) -> np.ndarray:
    """Tileable fbm (octaves: wavelength in nodes, weight; pkn pixels per node), mean 0, spread 1, float32.
    The fine octaves break up the patch edges (8–2 nodes alone give smooth cloud-like patches with Gaussian noise)."""
    s = sum(g * periodisches_rauschen(rng, kante, k * pkn / 3) for k, g in oktaven)
    return ((s - s.mean()) / s.std()).astype(np.float32)


def _vormischen(farbe: np.ndarray, hoehe: np.ndarray, kante: int, rng) -> tuple[np.ndarray, np.ndarray]:
    """Place a material (edge m) on the tile (edge kante, a multiple of m) with a random offset per cell corner
    (tileable, integer: no blur), weights^3, blended around the mean preserving variance."""
    m = farbe.shape[0]
    n = kante // ZELLE
    vers = rng.integers(0, m, (n, n, 2))
    mf, mh = farbe.reshape(-1, 3).mean(0), hoehe.mean()
    t = (np.arange(ZELLE) + 0.5) / ZELLE
    out_f = np.empty((kante, kante, 3), np.float32)
    out_h = np.empty((kante, kante), np.float32)
    for cy in range(n):
        wy = np.stack([1 - t, t])  # weight of the upper and lower corner
        for cx in range(n):
            acc_f, acc_h, gsum, g2 = 0.0, 0.0, 0.0, 0.0
            for dy in (0, 1):
                for dx in (0, 1):
                    oy, ox = vers[(cy + dy) % n, (cx + dx) % n]
                    ys = (np.arange(cy * ZELLE, (cy + 1) * ZELLE) + oy) % m
                    xs = (np.arange(cx * ZELLE, (cx + 1) * ZELLE) + ox) % m
                    g = (wy[dy][:, None] * (wy[dx][None, :])) ** 3
                    acc_f = acc_f + g[..., None] * (farbe[np.ix_(ys, xs)] - mf)
                    acc_h = acc_h + g * (hoehe[np.ix_(ys, xs)] - mh)
                    gsum, g2 = gsum + g, g2 + g * g
            # (normalised weights w = g / gsum: Σ w (s − m) / sqrt(Σ w²) = Σ g (s − m) / sqrt(Σ g²))
            norm = np.sqrt(g2)
            sl = (slice(cy * ZELLE, (cy + 1) * ZELLE), slice(cx * ZELLE, (cx + 1) * ZELLE))
            out_f[sl] = mf + acc_f / norm[..., None]
            out_h[sl] = mh + acc_h / norm
    return out_f, out_h


def mischen(mats: list[tuple[np.ndarray, np.ndarray]], vorsprung: list[float], st: dict, seed: int, kante: int,
            pkn: float = PX_PRO_KNOTEN, oktaven=WIESEN_OKTAVEN) -> np.ndarray:
    """Pre-blended tileable terrain texture (uint8 RGB): materials (colour, height) with a noise-driven height blend.
    Two passes (blend values first, then colours) so that not all materials are in memory at once at edge 4096; one
    random generator per material (seed, i), both passes draw the same values."""
    werte = []
    for i, (vs, m) in enumerate(zip(vorsprung, mats)):
        rng = np.random.default_rng([seed, i])
        _, h = _vormischen(*m, kante, rng)
        werte.append(vs + st["vielfalt"] * _periodisches_fbm(rng, kante, pkn, oktaven)
                     + np.float32(0.35) * (h - h.mean()))
        del h
    w = np.stack(werte, -1)
    del werte
    w -= w.max(-1, keepdims=True) - np.float32(st["kante"])
    np.clip(w, 0, None, out=w)
    w /= w.sum(-1, keepdims=True)
    out = np.zeros((kante, kante, 3), np.float32)
    for i, m in enumerate(mats):
        f, _ = _vormischen(*m, kante, np.random.default_rng([seed, i]))
        out += w[..., i:i + 1] * f
        del f
    return np.clip(np.round(out * 255), 0, 255).astype(np.uint8)


def kachel(art: str, satz: Satz, seed: int, kante: int = KACHEL) -> np.ndarray:
    """Pre-blended tile of a meadow type from the set (strengths s1–s3, 224 px/node)."""
    mats = []
    for n in MATERIALIEN:
        bl = art in BLUETEN and n == ("klee" if art == "gl_meadowFlowers" else "gras")
        m = satz.mat_bluete[art] if bl else satz.mat[n]
        mats.append((m["farbe"].astype(np.float32), m["hoehe"].astype(np.float32)))
    return mischen(mats, [WIESENMISCHUNG[art][n] for n in MATERIALIEN], STAERKEN[satz.staerke], seed, kante)


def material_rgba(m: dict) -> np.ndarray:
    """Material for the v2 shader: RGB colour with baked light, A height."""
    return np.clip(np.round(np.dstack([m["farbe"], m["hoehe"]]) * 255), 0, 255).astype(np.uint8)


def bauen(staerke: str, ziel: Path | None = None) -> Path:
    """Pure terrain package boden2-<staerke>/ (only `boden`, `eintraege` empty): per meadow type the pre-blended tile
    (`datei`, v1) with provenance, plus `boden_materialien` (RGBA) and the blend for the v2 shader."""
    paket = ziel or paket_ordner(f"boden2-{staerke}")
    (paket / "boden" / "mat").mkdir(parents=True, exist_ok=True)
    satz = Satz(staerke)
    st = STAERKEN[staerke]
    mats = {}
    for n, m in satz.mat.items():
        bild = material_rgba(m)
        Image.fromarray(bild, "RGBA").save(paket / "boden" / "mat" / f"{n}.png", optimize=True)
        mats[n] = {"datei": f"boden/mat/{n}.png", "px_pro_knoten": PX_PRO_KNOTEN,
                   "herkunft": {"quelle": MATERIALIEN[n]["quelle"], "lizenz": CC0[MATERIALIEN[n]["quelle"]],
                                "parameter": MATERIALIEN[n],
                                "pixel_sha256": hashlib.sha256(bild.tobytes()).hexdigest()}}
    boden = []
    for i, art in enumerate(WIESEN):
        seed = 2000 + i
        bild = kachel(art, satz, seed)
        datei = f"boden/{art}.png"
        Image.fromarray(bild).save(paket / datei, optimize=True)
        par = {"staerke": st, "mischung": WIESENMISCHUNG[art], "materialien": MATERIALIEN, "blueten": BLUETEN.get(art),
               "spiel_schatten": SPIEL_SCHATTEN, "heute_mittel": HEUTE_MITTEL, "kachel": KACHEL, "zelle": ZELLE}
        boden.append({"terrain": art, "datei": datei, "px_pro_knoten": PX_PRO_KNOTEN,
                      "mischung": WIESENMISCHUNG[art], "vielfalt": st["vielfalt"], "kante": st["kante"],
                      "hoehenblende": 0.35, "wellen_knoten": [8, 4, 2],
                      "herkunft": {"verfahren": "boden2", "staerke": staerke, "seed": seed, "parameter": par,
                                   "lizenz": "ambientCG, CC0 1.0",
                                   "parameter_sha256": sha(par), "pixel_sha256": hashlib.sha256(bild.tobytes())
                                   .hexdigest()}})
    hd = {"version": 1, "name": f"boden2-{staerke}", "id": f"boden2-{staerke}", "titel": TITEL[staerke],
          "experimentell": True, "quelle": f"{BAU_QUELLE}boden2-{staerke}", "eintraege": [],
          "boden_materialien": mats, "boden": boden}
    hd_schreiben(paket, hd)
    quellen = sorted({MATERIALIEN[n]["quelle"] for n in MATERIALIEN})
    (paket / "LIZENZ.txt").write_text(encoding="utf-8", data=lizenz_text(f"boden2-{staerke}", quellen))
    return paket


# --- Landscape packages: all terrain types of a landscape, v1 tile 2048² at 168 px/node -----------------------------

def _periodisch_skalieren(a: np.ndarray, kante: int) -> np.ndarray:
    """Scale a tileable image (H×W[×C], float) to kante²: tile 3×3, Lanczos per channel, crop the centre."""
    kan = a[..., None] if a.ndim == 2 else a
    out = np.empty((kante, kante, kan.shape[2]), np.float32)
    for c in range(kan.shape[2]):
        gross = Image.fromarray(np.tile(kan[..., c], (3, 3)).astype(np.float32), "F")
        out[..., c] = np.asarray(gross.resize((3 * kante, 3 * kante), Image.LANCZOS))[kante:2 * kante, kante:2 * kante]
    return out if a.ndim == 3 else out[..., 0]


class LandSatz:
    """Materials of one strength on demand (once per name), plus the blossom variants of the meadows."""

    def __init__(self, staerke: str, variante: str | None = None):
        self.staerke = staerke
        self.variante = variante
        self.mat: dict[str, dict] = {}

    def get(self, name: str, art: str | None = None) -> dict:
        key = name
        bl = art in BLUETEN and name == ("klee" if art == "gl_meadowFlowers" else "gras")
        lbl = art in LAND_BLUETEN and name == LAND_BLUETEN[art][0]
        if bl or lbl:
            key = f"{name}@{art}"
        if key not in self.mat:
            if name not in self.mat:
                self.mat[name] = material(name, STAERKEN[self.staerke], self.variante)
            if bl:
                self.mat[key] = blueten(self.mat[name], BLUETEN[art], 7 + list(BLUETEN).index(art))
            elif lbl:
                self.mat[key] = blueten(self.mat[name], LAND_BLUETEN[art][1], 20 + list(LAND_BLUETEN).index(art))
        return self.mat[key]


def land_kachel(art: str, satz: LandSatz, seed: int, kante: int = V1_KACHEL,
                pkn: float = V1_PX_PRO_KNOTEN, blueten: bool = True) -> np.ndarray:
    """Pre-blended v1 tile of a terrain type: materials (224 px/node) scaled to pkn, then blended. blueten=False:
    the materials without the type's blossom dots (BLUETEN, LAND_BLUETEN)."""
    mischung = ARTEN[art]["mischung"]
    mats = []
    for n in mischung:
        m = satz.get(n, art if blueten else None)
        mk = round(m["farbe"].shape[0] * pkn / PX_PRO_KNOTEN)
        mats.append((np.clip(_periodisch_skalieren(m["farbe"], mk), 0, 1), _periodisch_skalieren(m["hoehe"], mk)))
    st = {**STAERKEN[satz.staerke], **({"vielfalt": ARTEN[art]["vielfalt"]} if "vielfalt" in ARTEN[art] else {}),
          **({"kante": ARTEN[art]["kante"]} if "kante" in ARTEN[art] else {})}
    return mischen(mats, list(mischung.values()), st, seed, kante, pkn, ARTEN[art].get("wellen", WIESEN_OKTAVEN))


def art_seed(art: str) -> int:
    """Seed of a type's tile: 3000 + position in ARTEN, where types with their own method (`steine`) count after all
    blended types. This keeps the seeds of the other types stable regardless of where `wl_alpPasture` is listed in
    ARTEN."""
    ordnung = [a for a, d in ARTEN.items() if d.get("verfahren") != "steine"]
    ordnung += [a for a, d in ARTEN.items() if d.get("verfahren") == "steine"]
    return 3000 + ordnung.index(art)


def paket_bauen(name: str, ziel: Path | None = None, arten: list[str] | None = None) -> Path:
    """Pure terrain package <name>/ (PAKETE) with all terrain types of the landscape: per type the v1 tile (`datei`)
    with provenance, plus `boden_materialien` (RGBA 1024², 224 px/node) and the blend for the v2 contract."""
    cfg = PAKETE[name]
    paket = ziel or paket_ordner(name)
    (paket / "boden" / "mat").mkdir(parents=True, exist_ok=True)
    satz = LandSatz(cfg["staerke"])
    st = STAERKEN[cfg["staerke"]]
    lands = cfg["landschaft"] if isinstance(cfg["landschaft"], tuple) else (cfg["landschaft"],)
    arten_wahl = arten
    arten = arten or [a for a, d in ARTEN.items() if d["landschaft"] in lands]
    alle = {**MATERIALIEN, **LAND_MATERIALIEN}
    boden, benutzt = [], {}
    for art in arten:
        seed = art_seed(art)
        datei = f"boden/{art}.png"
        if ARTEN[art].get("verfahren") == "steine":
            boden.append(_stein_eintrag(paket, name, art, seed, datei))
            print(f"{name}: {art}", flush=True)
            continue
        bild = land_kachel(art, satz, seed)
        Image.fromarray(bild).save(paket / datei, optimize=True)
        mischung = ARTEN[art]["mischung"]
        benutzt.update({n: alle[n] for n in mischung})
        wellen = ARTEN[art].get("wellen", WIESEN_OKTAVEN)
        vielfalt = ARTEN[art].get("vielfalt", st["vielfalt"])
        par = {"staerke": st, "mischung": mischung, "wellen": wellen, "vielfalt": vielfalt,
               "materialien": {n: alle[n] for n in mischung},
               "blueten": BLUETEN.get(art, LAND_BLUETEN.get(art)), "spiel_schatten": SPIEL_SCHATTEN,
               "heute_mittel": HEUTE_MITTEL,
               "kachel": V1_KACHEL, "px_pro_knoten": V1_PX_PRO_KNOTEN, "zelle": ZELLE}
        boden.append({"terrain": art, "datei": datei, "px_pro_knoten": V1_PX_PRO_KNOTEN, "mischung": mischung,
                      "vielfalt": vielfalt, "kante": st["kante"], "hoehenblende": 0.35,
                      "wellen_knoten": [k for k, _ in wellen][:3],
                      "herkunft": {"verfahren": "boden2-land", "paket": name, "staerke": cfg["staerke"], "seed": seed,
                                   "parameter": par, "lizenz": "ambientCG, CC0 1.0", "parameter_sha256": sha(par),
                                   "pixel_sha256": hashlib.sha256(bild.tobytes()).hexdigest()}})
        print(f"{name}: {art}", flush=True)
    mats = {}
    for n, par in benutzt.items():
        bild = material_rgba(satz.get(n))
        Image.fromarray(bild, "RGBA").save(paket / "boden" / "mat" / f"{n}.png", optimize=True)
        mats[n] = {"datei": f"boden/mat/{n}.png", "px_pro_knoten": PX_PRO_KNOTEN,
                   "herkunft": {"quelle": par["quelle"], "lizenz": CC0[par["quelle"]], "parameter": par,
                                "pixel_sha256": hashlib.sha256(bild.tobytes()).hexdigest()}}
    hd = {"version": 1, "name": name, "id": name, "titel": cfg["titel"], "experimentell": True,
          "quelle": f"{BAU_QUELLE}{name}", "eintraege": [], "boden_materialien": mats, "boden": boden}
    # stones of lava with stones (block boden_lava, RGBA: stone colour and coverage); without effect in game as long
    # as the fork's LavaSurface does not sample them instead of the original texture
    lava = [a for a, d in STEINARTEN.items() if d["lava"] > 0 and "oed" in lands and (not arten_wahl or a in arten_wahl)]
    if lava:
        (paket / "boden" / "lava").mkdir(parents=True, exist_ok=True)
        hd["boden_lava"] = [_stein_eintrag(paket, name, a, 4000 + i, f"boden/lava/{a}.png") for i, a in
                            enumerate(lava)]
    hd_schreiben(paket, hd)
    quellen = sorted({p["quelle"] for p in benutzt.values()}
                     | ({KOPFSTEIN["korn"], KOPFSTEIN["fugen_korn"]} if any(e["herkunft"]["verfahren"] == "boden2-steine"
                                                                         for e in boden + hd.get("boden_lava", []))
                        else set()))
    (paket / "LIZENZ.txt").write_text(encoding="utf-8", data=lizenz_text(name, quellen))
    return paket


# --- Cobblestone ground and lava stones -------------------------------------------------------------------------------
# Wasteland, TEX6: wl_alpPasture (S2 0x12; kind mountain, but buildable) is the paving at the lava lake, drawn by the
# fork with the cobblestone ground (terrainLavaGround); wl_lavaFewStone/wl_lavaManyStone (S2 2/3) are lava with stones
# whose stones the lava shader takes from the texture. Original palette: stone olive (71, 71, 47), light edge blue-grey
# (83, 87, 95), shaded side grey (51, 51, 59), joint dark blue-green (7, 47, 35)/(0, 27, 35); lava red (135, 0, 0)
# and embers (123, 59, 19). About 3.6 stones per node (spacing 8.9 texels at 32 texels per node), i.e. stones of
# about 46 px at 168 px/node. Structure (stone size, joints, colours) is preserved: stones from a distorted, tileable
# Voronoi grid, grain from Rock030 (CC0), joint fill from Ground036 (CC0), relief baked with the game's fixed sun,
# then each channel brought to the mean of the original (times `ton`).
KOPFSTEIN = {
    "stein": (71, 71, 47), "stein_grau": (64, 66, 66), "licht": (83, 87, 95), "fuge": (7, 47, 35),
    "fuge_tief": (0, 27, 35),
    "zellen": 44,            # stones per tile edge (2048 px: 46.5 px per stone)
    "versatz": 0.75,         # random offset of the stone centres within the cell (0 = grid)
    "verzerrung": 3.5,       # distortion of the outlines in px (wavelength `verzerrung_wl`)
    "verzerrung_wl": 28.0,
    "fuge_px": 1.1,          # half joint width in px (varies with noise ±`fuge_streuung`)
    "fuge_streuung": 0.3,
    "rundung_px": 7.0,       # width of the rounded stone edge
    "ecken_px": 4.0,         # rounding of the cell corners (soft minimum of the distances to the neighbours)
    "neigung": 0.35,         # tilt per stone (share of the height across the stone)
    "farbstreuung": 0.07,    # brightness spread per stone
    "grau_anteil": 0.3,      # maximum share of grey instead of olive per stone
    "korn": "Rock030", "korn_kontrast": 0.45, "korn_hoehe": 0.25,
    "fugen_korn": "Ground036", "fugen_kontrast": 0.5,
    "tiefe": 18.0,           # stone height in px for the relief
    "relief": 0.5, "lichtkante": 0.25, "ao": 0.15,
}
# Per type: original crop in TEX6 (x, y, w, h), share of lava cells, tone (factor on the original mean)
STEINARTEN = {
    # Tone 0.68: the cobblestone stage of terrain_lava_ground darkens the ground by 0.68; the fork disables this
    # stage for HD (TerrainSurface DrawScope: isHd → lavaGround off), so the tone is baked into the tile. Per-channel
    # factors on the target keep it as warm as the original cobblestone ground next to the lava.
    "wl_alpPasture": {"original": (48, 144, 32, 31), "lava": 0.0, "ton": 0.68, "abgleich": (1.0, 0.93, 0.865)},
    # lava with stones: RGB the stones (mean of the original's stone texels, without tone: the lava shader tints with
    # terrainLavaGround::getStoneTone), A the stone coverage (1 stone and joint, 0 lava, soft edge)
    "wl_lavaManyStone": {"original": (96, 0, 37, 31), "lava": 0.12, "ton": 1.0},
    "wl_lavaFewStone": {"original": (0, 0, 30, 30), "lava": 0.25, "ton": 1.0, "einzeln": True,
                        "abstand_px": 2.0, "kante_px": 10.0},
}


def _voronoi(kante: int, n: int, punkte: np.ndarray, wx: np.ndarray, wy: np.ndarray, rund: float = 3.0,
             lava: np.ndarray | None = None, streifen: int = 256):
    """Tileable Voronoi on the distorted pixel grid: distance to the border (px, rounded corners), cell number,
    relative distance to the centre (vector to the centre in px) and (with `lava`, per cell) the distance to the
    nearest border of a lava cell (also rounded; infinite without lava nearby)."""
    cs = kante / n
    rand = np.empty((kante, kante), np.float32)
    zur_lava = np.full((kante, kante), np.inf, np.float32)
    zid = np.empty((kante, kante), np.int32)
    rel = np.empty((kante, kante, 2), np.float32)
    for r0 in range(0, kante, streifen):
        ys, xs = np.mgrid[r0:r0 + streifen, 0:kante].astype(np.float64)
        px, py = xs + 0.5 + wx[r0:r0 + streifen], ys + 0.5 + wy[r0:r0 + streifen]
        ci, cj = np.floor(px / cs).astype(np.int64), np.floor(py / cs).astype(np.int64)
        kand = []
        for dj in (-1, 0, 1):
            for di in (-1, 0, 1):
                ni, nj = ci + di, cj + dj
                ii, jj = ni % n, nj % n
                qx, qy = (ni + punkte[jj, ii, 0]) * cs, (nj + punkte[jj, ii, 1]) * cs
                kand.append((np.hypot(px - qx, py - qy), jj * n + ii, qx, qy))
        d = np.stack([k[0] for k in kand])
        a = np.argmin(d, 0)
        take = lambda idx, i: np.take_along_axis(np.stack([k[i] for k in kand]), idx[None], 0)[0]  # noqa: E731
        d1 = take(a, 0)
        q1 = np.stack([take(a, 2), take(a, 3)], -1)
        # distance to each perpendicular bisector between the own and another centre, softly minimised (smoothing
        # `rund` px): cell corners round off like fieldstones
        summe = np.zeros_like(d1)
        summe_lava = np.zeros_like(d1)
        for dk, idk, qx, qy in kand:
            abst = np.hypot(qx - q1[..., 0], qy - q1[..., 1])
            fremd = abst > 1e-6
            e = np.where(fremd, (dk ** 2 - d1 ** 2) / (2 * np.maximum(abst, 1e-6)), np.inf)
            w = np.exp(-np.minimum(e, 60 * rund) / rund)
            summe += w
            if lava is not None:
                summe_lava += np.where(lava[idk], w, 0.0)
        rand[r0:r0 + streifen] = -rund * np.log(np.maximum(summe, 1e-30))
        if lava is not None:
            zur_lava[r0:r0 + streifen] = np.where(summe_lava > 1e-30, -rund * np.log(np.maximum(summe_lava, 1e-30)),
                                                  np.inf)
        zid[r0:r0 + streifen] = take(a, 1)
        rel[r0:r0 + streifen] = np.stack([px, py], -1) - q1
    return rand, zid, rel, zur_lava


def _korn(asset: str, kante: int) -> tuple[np.ndarray, np.ndarray]:
    """Brightness deviation (relative, mean 0) and height (0–1) of a CC0 source, tileable at kante²."""
    f = _quelle(asset, "Color")
    h = _quelle(asset, "Displacement")
    if f.shape[0] != kante:
        f, h = np.clip(_periodisch_skalieren(f, kante), 0, 1), _periodisch_skalieren(h, kante)
    luma = f @ LUMA
    return (luma / max(luma.mean(), 1e-6) - 1).astype(np.float32), \
        ((h - h.min()) / max(np.ptp(h), 1e-6)).astype(np.float32)


# Means of the original crops in TEX6 (all texels, stone texels only; sRGB 0-1, float64). The core reads no original
# data; the values are also stored in herkunft.parameter of each stone tile.
ORIGINAL_MITTEL = {
    "wl_alpPasture": (
        (0.19713393421884998, 0.243485135989881, 0.19437065148640129),
        (0.19713393421884998, 0.243485135989881, 0.19437065148640129)),
    "wl_lavaManyStone": (
        (0.2474007214045142, 0.2015624732892286, 0.15392926132964108),
        (0.17034673756508412, 0.22960008862302073, 0.18931206380857485)),
    "wl_lavaFewStone": (
        (0.4327058823529352, 0.0941612200435736, 0.05728104575163441),
        (0.16845159588499103, 0.23580409742372369, 0.18473577771915986)),
}


def original_mittel(art: str) -> tuple[np.ndarray, np.ndarray]:
    """Mean of the original crop (all texels) and of the stone texels (without lava: red not clearly above green and
    blue, as in LavaSurface.frag.glsl) in sRGB 0-1 (constants ORIGINAL_MITTEL)."""
    alle, stein = ORIGINAL_MITTEL[art]
    return np.array(alle, np.float64), np.array(stein, np.float64)


def steinkachel(art: str, seed: int, kante: int = V1_KACHEL, par: dict | None = None) -> np.ndarray:
    """Tile of the cobblestone ground or of the lava stones (uint8; RGB, RGBA with coverage for lava with stones)."""
    p = {**KOPFSTEIN, **(par or {})}
    sa = STEINARTEN[art]
    rng = np.random.default_rng(seed)
    n = p["zellen"]
    punkte = 0.5 + p["versatz"] * (rng.random((n, n, 2)) - 0.5)
    wx = (p["verzerrung"] * periodisches_rauschen(rng, kante, p["verzerrung_wl"])).astype(np.float32)
    wy = (p["verzerrung"] * periodisches_rauschen(rng, kante, p["verzerrung_wl"])).astype(np.float32)
    # per stone: tilt, height, brightness, grey share; per cell: lava yes/no
    kipp = rng.standard_normal((n * n, 2)).astype(np.float32) * p["neigung"]
    hoch = (1 + 0.15 * rng.standard_normal(n * n)).astype(np.float32)
    hell = (1 + p["farbstreuung"] * rng.standard_normal(n * n)).astype(np.float32)
    grau = (p["grau_anteil"] * rng.random(n * n)).astype(np.float32)
    lava = rng.random(n * n) < sa["lava"]
    rand, zid, rel, zur_lava = _voronoi(kante, n, punkte, wx, wy, p["ecken_px"], lava if sa["lava"] > 0 else None)
    del wx, wy
    fuge = p["fuge_px"] * (1 + p["fuge_streuung"] * periodisches_rauschen(rng, kante, 6.0)).astype(np.float32)
    s = np.clip((rand - fuge) / p["rundung_px"], 0, 1)
    kuppe = np.sqrt(1 - (1 - s) ** 2)
    cs = kante / n
    # (without source, None: no grain; for tests without CC0 data)
    leer = (np.zeros((kante, kante), np.float32), np.zeros((kante, kante), np.float32))
    korn_l, korn_h = _korn(p["korn"], kante) if p["korn"] else leer
    fk_l, fk_h = _korn(p["fugen_korn"], kante) if p["fugen_korn"] else leer
    hoehe = (kuppe * hoch[zid] * (1 + (rel[..., 0] * kipp[zid, 0] + rel[..., 1] * kipp[zid, 1]) / cs)
             + p["korn_hoehe"] * kuppe * korn_h + 0.15 * (1 - kuppe) * fk_h)
    del rel
    # relief with the sun (as in material()), normalised to the flat surface
    gx, gy = _gradient(hoehe * p["tiefe"])
    nrm = np.stack([-gx, -gy, np.ones_like(gx)], -1)
    nrm /= np.linalg.norm(nrm, axis=-1, keepdims=True)
    del gx, gy
    sonne = SUN_LIGHT / np.linalg.norm(SUN_LIGHT)
    licht = (np.clip(nrm @ sonne, 0, None) / sonne[2]).astype(np.float32)
    del nrm
    licht /= licht.mean()
    c = lambda k: np.array(p[k], np.float32) / 255  # noqa: E731
    stein = (c("stein") * (1 - grau[zid])[..., None] + c("stein_grau") * grau[zid][..., None]) * hell[zid][..., None]
    stein = stein * (1 + p["korn_kontrast"] * korn_l)[..., None]
    stein = stein * (1 + p["relief"] * (licht - 1))[..., None]
    # light edge: faces tilted towards the sun shift towards the blue-grey of the original
    lk = np.clip((licht - 1) * 2, 0, 1)[..., None] * p["lichtkante"]
    stein = stein * (1 - lk) + c("licht") * (1 + 0.4 * (licht[..., None] - 1)) * lk
    tief = np.clip(1 - rand / np.maximum(fuge, 0.5), 0, 1)[..., None]
    fugenfarbe = (c("fuge") * (1 - tief) + c("fuge_tief") * tief) * (1 + p["fugen_kontrast"] * fk_l)[..., None]
    # ambient occlusion: stone darker towards the joint
    stein = stein * (1 - p["ao"] * (1 - kuppe))[..., None]
    deck = np.clip(rand - fuge + 0.75, 0, 1.5)[..., None] / 1.5  # 1.5 px edge smoothing
    rgb = fugenfarbe * (1 - deck) + stein * deck
    del stein, fugenfarbe, korn_l, korn_h, fk_l, fk_h, licht
    alle, steine = original_mittel(art)
    alpha = None
    if sa["lava"] > 0:
        # coverage: lava cell 0; towards the lava the stone rounds off (edge over 2 rounding widths, soft for the
        # glowing fringe of the shader). Lava with many stones: joints between two stones stay stone (dark as in the
        # original); with few stones (`einzeln`) each stone lies on its own in the lava
        grenze = rand if sa.get("einzeln") else zur_lava
        weich = np.clip((grenze - fuge - sa.get("abstand_px", 0.0)) / sa.get("kante_px", 2 * p["rundung_px"]), 0, 1)
        alpha = np.where(lava[zid], 0.0, weich * weich * (3 - 2 * weich)).astype(np.float32)
        ziel = steine * sa["ton"]
        gewicht = (~lava[zid]).astype(np.float32)
    else:
        ziel = alle * sa["ton"] * np.array(sa.get("abgleich", (1.0, 1.0, 1.0)))
        gewicht = np.ones(rgb.shape[:2], np.float32)
    mittel = (rgb * gewicht[..., None]).reshape(-1, 3).sum(0) / max(float(gewicht.sum()), 1.0)
    rgb = rgb * (ziel / np.maximum(mittel, 1e-4))
    if alpha is not None:
        # lava cells get the mean stone colour (no colour fringe when filtering and in the mipmaps); stone cells keep
        # their colour under the soft edge, which the shader cuts with its threshold
        stein_zelle = (~lava[zid])[..., None]
        rgb = np.where(stein_zelle, rgb, ziel)
        return np.clip(np.round(np.dstack([rgb, alpha]) * 255), 0, 255).astype(np.uint8)
    return np.clip(np.round(rgb * 255), 0, 255).astype(np.uint8)


def _stein_eintrag(paket: Path, name: str, art: str, seed: int, datei: str) -> dict:
    """Build a stone tile, save it and describe it with provenance as an element of `boden` or `boden_lava`."""
    bild = steinkachel(art, seed)
    Image.fromarray(bild, "RGBA" if bild.shape[2] == 4 else "RGB").save(paket / datei, optimize=True)
    alle, steine = original_mittel(art)
    par = {"kopfstein": KOPFSTEIN, "art": STEINARTEN[art], "kachel": V1_KACHEL, "px_pro_knoten": V1_PX_PRO_KNOTEN,
           "original_mittel": [round(float(v), 5) for v in alle],
           "original_stein_mittel": [round(float(v), 5) for v in steine]}
    return {"terrain": art, "datei": datei, "px_pro_knoten": V1_PX_PRO_KNOTEN,
            "herkunft": {"verfahren": "boden2-steine", "paket": name, "seed": seed, "parameter": par,
                         "lizenz": "ambientCG, CC0 1.0 (Rock030, Ground036); Steine prozedural",
                         "parameter_sha256": sha(par), "pixel_sha256": hashlib.sha256(bild.tobytes()).hexdigest()}}


# --- Calm lawn as separate packages ----------------------------------------------------------------------------------
# boden3 = boden2 with variant c2 (painted grass on all grass-like greenland terrains). It has its own ID instead of
# rebuilding boden2, so other blocks of boden2 (boden_lava) stay independent; the overlay build takes any existing
# boden2 as base and only touches the meadows.
RUHE_PAKETE = {**{f"boden2-ruhe-{v}": v for v in RUHE}, "boden3": "c2"}
RUHE_TITEL = {"c2": "Boden 2, Rasen ruhig c2 (gemalte Halme auch Savanne, Steppe, Bergwiese)", "a": "Boden 2, Rasen ruhig a (Relief weicher)",
              "b": "Boden 2, Rasen ruhig b (Relief weicher, Struktur als Farbton)",
              "c": "Boden 2, Rasen ruhig c (gemalte Halme)"}


RUHE_PAKET_TITEL = {"boden3": "Boden 3 (gemalte Halme)"}


def ruhe_paket_bauen(name: str, basis: Path | None = None, ziel: Path | None = None) -> Path:
    """Package `boden2-ruhe-<a|b|c>` or `boden3` (= c): reflink copy of package `boden2`, with only the greenland
    meadows (gl_meadow1–3, gl_meadowFlowers) and their materials (RUHE_MATERIALIEN) rebuilt with the variant. Wasteland,
    winter, savanna, steppe, desert and mountain meadow stay byte-identical to `boden2`."""
    import shutil
    var = RUHE_PAKETE[name]
    basis = basis or vorhandenes_paket("boden2")
    paket = ziel or paket_ordner(name)
    if paket.exists():
        shutil.rmtree(paket)
    paket.parent.mkdir(parents=True, exist_ok=True)
    _kopie(basis, paket)
    hd = json.loads((paket / "hd.json").read_text(encoding="utf-8"))
    satz = LandSatz("s1", var)
    st = STAERKEN["s1"]
    alle = {**MATERIALIEN, **LAND_MATERIALIEN}
    mats = RUHE[var].get("materialien", RUHE_MATERIALIEN)
    for n in mats:
        bild = material_rgba(satz.get(n))
        datei = paket / hd["boden_materialien"][n]["datei"]
        datei.unlink()
        Image.fromarray(bild, "RGBA").save(datei, optimize=True)
        hd["boden_materialien"][n]["herkunft"] = {
            "quelle": alle[n]["quelle"], "lizenz": CC0[alle[n]["quelle"]], "parameter": alle[n],
            "ruhe": {"variante": var, **RUHE[var]}, "pixel_sha256": hashlib.sha256(bild.tobytes()).hexdigest()}
    for e in hd["boden"]:
        art = e["terrain"]
        if not (art in WIESEN or (art in ARTEN and ARTEN[art]["landschaft"] == "gruen"
                                  and set(ARTEN[art]["mischung"]) & set(mats))):
            continue
        seed = art_seed(art)
        bild = land_kachel(art, satz, seed)
        datei = paket / e["datei"]
        datei.unlink()
        Image.fromarray(bild).save(datei, optimize=True)
        h = e["herkunft"]
        h["ruhe"] = {"variante": var, **RUHE[var]}
        h["pixel_sha256"] = hashlib.sha256(bild.tobytes()).hexdigest()
        h["parameter_sha256"] = sha(h["parameter"], h["ruhe"])
        print(f"{name}: {art}", flush=True)
    hd.update({"name": name, "id": name, "titel": RUHE_PAKET_TITEL.get(name, RUHE_TITEL[var]), "quelle": f"{BAU_QUELLE}{name}"})
    hd_schreiben(paket, hd)
    quellen = sorted({alle[n]["quelle"] for n in hd["boden_materialien"]})
    (paket / "LIZENZ.txt").write_text(encoding="utf-8", data=lizenz_text(name, quellen))
    return paket


# --- boden4: boden3 + alpine mountain meadow + rock mountains ----------------------------------------------------
# Mountain meadow: type gl_mountainMeadow from painted grass (bergwiese_gras), rock in the mountain material
# (gebirge_1) and small moss cushions. The leads are noise standard deviations: grass 0, rock 0, moss -0.5. A fine
# mix needs low variety, a high height blend and a rock lead near 0 (threshold effect: from +0.1 large areas, from
# -0.5 no rock).
BERG_WELLEN = ((0.5, 0.35), (0.25, 0.3), (0.125, 0.2), (0.0625, 0.15))
BERGWIESE = {"mischung": {"bergwiese_gras": 0.0, "gebirge_1": 0.0, "moos": -0.5}, "wellen": BERG_WELLEN, "vielfalt": 0.1,
             "hoehenblende": 3.8}

# Mountains: Rock030 instead of the original texture. Colour: mean colour of the respective original texture (TEX5);
# the light/dark grading of the mountain types (mountains 3 and 4 darker, marking where mining is possible) is kept,
# only the structure changes. `GEBIRGE_ABGLEICH` corrects the colour as seen in game.
GEBIRGE_ORIG = {"gl_mountain1": (158, 138, 108), "gl_mountain2": (157, 138, 108), "gl_mountain3": (150, 131, 102),
                "gl_mountain4": (144, 125, 96), "gl_flatMountain": (157, 138, 108),
                # wasteland (TEX6, mean of the 32×31 areas at (0|48|96|144, 48)); flatMountain = area of mountain 2
                "wl_mountain1": (77.5, 79.8, 79.0), "wl_mountain2": (72.0, 70.4, 72.1), "wl_mountain3": (71.6, 64.6, 55.8),
                "wl_mountain4": (71.1, 58.8, 39.6), "wl_flatMountain": (72.0, 70.4, 72.1)}
GEBIRGE_MATERIAL = {"gl_mountain1": "gebirge_1", "gl_mountain2": "gebirge_2", "gl_mountain3": "gebirge_3",
                    "gl_mountain4": "gebirge_4", "gl_flatMountain": "gebirge_2",
                    "wl_mountain1": "gebirge_oed_1", "wl_mountain2": "gebirge_oed_2", "wl_mountain3": "gebirge_oed_3",
                    "wl_mountain4": "gebirge_oed_4", "wl_flatMountain": "gebirge_oed_2"}
GEBIRGE_ABGLEICH = (1.09, 1.09, 1.09)  # per-channel factor on the target colour, matched in game (1.0 came out 10–12 % darker, 1.11 2 % brighter)
BODEN4 = "boden4"
BODEN4_TITEL = "Boden 4 (Halme, Bergwiese, Fels-Gebirge)"


def _gebirge_farbe(textur: tuple, abgleich: tuple = GEBIRGE_ABGLEICH) -> tuple:
    """Material `farbe` that gives the material the mean colour `textur` at strength s1 (share 0.6 between reference
    and target); reference = the original colour itself, so target = reference times `abgleich`."""
    st = STAERKEN["s1"]["farbe"]
    return tuple(round(sch * (t + (t * a - t) / st), 1) for t, a, sch in zip(textur, abgleich, SPIEL_SCHATTEN))


for _art, _name in GEBIRGE_MATERIAL.items():
    LAND_MATERIALIEN[_name] = {"quelle": "Rock030", "farbe": _gebirge_farbe(GEBIRGE_ORIG[_art]),
                               "bezug": GEBIRGE_ORIG[_art], "kontrast": 0.7, "bunt": 0.25, "relief": 0.9,
                               "tiefe": 24.0, "ao": 1.0, "kante": 1024}


def _material_eintragen(paket: Path, hd: dict, n: str, satz: "LandSatz") -> None:
    bild = material_rgba(satz.get(n))
    Image.fromarray(bild, "RGBA").save(paket / "boden" / "mat" / f"{n}.png", optimize=True)
    hd["boden_materialien"][n] = {
        "datei": f"boden/mat/{n}.png", "px_pro_knoten": PX_PRO_KNOTEN,
        "herkunft": {"quelle": LAND_MATERIALIEN[n]["quelle"], "lizenz": CC0[LAND_MATERIALIEN[n]["quelle"]],
                     "parameter": LAND_MATERIALIEN[n], "pixel_sha256": hashlib.sha256(bild.tobytes()).hexdigest()}}


def _bergwiese_anwenden(paket: Path, hd: dict, satz: "LandSatz") -> None:
    """Rebuild type `gl_mountainMeadow` of the package (v1 tile, blend BERGWIESE), plus material `gebirge_1`."""
    alle = {**MATERIALIEN, **LAND_MATERIALIEN}
    cfg = BERGWIESE
    for n in cfg["mischung"]:
        if n not in hd["boden_materialien"]:
            _material_eintragen(paket, hd, n, satz)
    art = "gl_mountainMeadow"
    alt = dict(ARTEN[art])
    ARTEN[art].update(mischung=cfg["mischung"], wellen=cfg["wellen"], vielfalt=cfg["vielfalt"])
    try:
        kachel = land_kachel(art, satz, art_seed(art))
    finally:
        ARTEN[art].update(alt)
    for e in hd["boden"]:
        if e["terrain"] != art:
            continue
        datei = paket / e["datei"]
        datei.unlink()
        Image.fromarray(kachel).save(datei, optimize=True)
        e["mischung"] = cfg["mischung"]
        e["wellen_knoten"] = [k for k, _ in cfg["wellen"]][:3]
        e["vielfalt"] = cfg["vielfalt"]
        e["hoehenblende"] = cfg["hoehenblende"]
        h = e["herkunft"]
        h["parameter"].update(mischung=cfg["mischung"], wellen=cfg["wellen"], vielfalt=cfg["vielfalt"],
                              hoehenblende=cfg["hoehenblende"], materialien={n: alle[n] for n in cfg["mischung"]})
        h["berg"] = dict(cfg)
        h["pixel_sha256"] = hashlib.sha256(kachel.tobytes()).hexdigest()
        h["parameter_sha256"] = sha(h["parameter"], h["ruhe"], h["berg"])


def _gebirge_anwenden(paket: Path, hd: dict, satz: "LandSatz", name: str) -> None:
    """Mountain types gl_/wl_mountain1–4 and flatMountain (v1 tile, one material each) and materials
    `gebirge_(oed_)1–4`."""
    st = STAERKEN["s1"]
    for n in sorted(set(GEBIRGE_MATERIAL.values())):
        _material_eintragen(paket, hd, n, satz)
    for art, mat in GEBIRGE_MATERIAL.items():
        ARTEN[art] = {"landschaft": "oed" if art.startswith("wl_") else "gruen", "mischung": {mat: 0.0}, "wellen": FEIN, "vielfalt": 0.0}
        seed = art_seed(art)
        bild = land_kachel(art, satz, seed)
        datei = f"boden/{art}.png"
        Image.fromarray(bild).save(paket / datei, optimize=True)
        par = {"staerke": st, "mischung": {mat: 0.0}, "materialien": {mat: LAND_MATERIALIEN[mat]},
               "gebirge": {"originalfarbe": GEBIRGE_ORIG[art], "abgleich": GEBIRGE_ABGLEICH},
               "spiel_schatten": SPIEL_SCHATTEN, "kachel": V1_KACHEL, "px_pro_knoten": V1_PX_PRO_KNOTEN, "zelle": ZELLE}
        eintrag = {"terrain": art, "datei": datei, "px_pro_knoten": V1_PX_PRO_KNOTEN, "mischung": {mat: 0.0},
                   "vielfalt": 0.0, "kante": st["kante"], "hoehenblende": 0.0,
                   "herkunft": {"verfahren": "boden4-gebirge", "paket": name, "staerke": "s1", "seed": seed,
                                "parameter": par, "lizenz": "ambientCG, CC0 1.0", "parameter_sha256": sha(par),
                                "pixel_sha256": hashlib.sha256(bild.tobytes()).hexdigest()}}
        hd["boden"] = [e for e in hd["boden"] if e["terrain"] != art] + [eintrag]
        del ARTEN[art]
        print(f"{name}: {art}", flush=True)


def boden4_bauen(name: str = BODEN4, basis: Path | None = None, ziel: Path | None = None) -> Path:
    """Package `boden4`: reflink copy of `boden3`, plus the mountain meadow (`gl_mountainMeadow`) and the rock
    mountains. All other files stay byte-identical to `boden3`."""
    import shutil
    basis = basis or vorhandenes_paket("boden3")
    paket = ziel or paket_ordner(name)
    if paket.exists():
        shutil.rmtree(paket)
    paket.parent.mkdir(parents=True, exist_ok=True)
    _kopie(basis, paket)
    hd = json.loads((paket / "hd.json").read_text(encoding="utf-8"))
    _bergwiese_anwenden(paket, hd, LandSatz("s1", "c2"))
    _gebirge_anwenden(paket, hd, LandSatz("s1", None), name)
    hd.update({"name": name, "id": name, "titel": BODEN4_TITEL, "quelle": f"{BAU_QUELLE}{name}"})
    hd_schreiben(paket, hd)
    quellen = sorted({{**MATERIALIEN, **LAND_MATERIALIEN}[n]["quelle"] for n in hd["boden_materialien"]})
    (paket / "LIZENZ.txt").write_text(encoding="utf-8", data=lizenz_text(name, quellen))
    return paket


# --- Light greenland beach: boden5 = boden4 + lighter, whiter sand -------------------------------------------------
# Measured in game: the original shows the sand at luma 225 (237, 212, 172); with the new look (lighting, colour
# grading) the same original sand arrives at luma 200, as does boden4 (211, 197, 154). The tone therefore does not come
# from the texture hue but from the darkening by the look (same for all terrains). boden5 only changes the target
# colour of `sand` and `sand_feucht` (greenland beach and desert gl_desert1/2); blend and seeds as in boden4.
# Wasteland beach (`oed_strand*`) and `sand_erde` stay. A lighter target colour alone barely changed the result
# (luma 197 → 201), since the look compresses highlights. Per strength, the mean colour is therefore raised and
# desaturated, contrast, relief, ambient occlusion and colour spread (`bunt`) are lowered, and highlights are softly
# compressed (`lichter`: knee, share). STRAND holds the values `boden5_bauen` applies per package (recipe: code with
# these parameters plus `herkunft.strand`).
STRAND = {
    "boden5": {"sand": {"farbe": (172, 158, 134), "kontrast": 0.45, "bunt": 0.2, "relief": 0.5, "ao": 0.2,
                        "lichter": (0.78, 0.7)},
               "sand_feucht": {"farbe": (162, 148, 126), "kontrast": 0.45, "bunt": 0.2, "relief": 0.5, "ao": 0.2,
                               "lichter": (0.78, 0.7)}},
    "boden5b": {"sand": {"farbe": (178, 166, 144), "kontrast": 0.45, "bunt": 0.2, "relief": 0.5, "ao": 0.2,
                         "lichter": (0.74, 0.9)},
                "sand_feucht": {"farbe": (168, 156, 136), "kontrast": 0.45, "bunt": 0.2, "relief": 0.5, "ao": 0.2,
                                "lichter": (0.74, 0.9)}},
    # boden6: same hue as boden5 (same channel ratio), texture about 13 % darker, calmer contrast and relief, stronger
    # highlight compression, to avoid flat white areas. The white appears on sunlit slopes (slope shading × look), not
    # in the structure: a knee alone lowered the flat white share only from 6.1 to 5.7 %. The look passes on a darker
    # texture only partially (texture −13 %, screen mean −2.5 %)
    "boden6": {"sand": {"farbe": (150, 138, 117), "kontrast": 0.35, "bunt": 0.2, "relief": 0.35, "ao": 0.2,
                        "lichter": (0.66, 1.0)},
               "sand_feucht": {"farbe": (141, 129, 110), "kontrast": 0.35, "bunt": 0.2, "relief": 0.35, "ao": 0.2,
                               "lichter": (0.66, 1.0)}},
}
STRAND_ARTEN = ("gl_desert1", "gl_desert2")
BODEN5 = "boden5"
BODEN5_TITEL = {"boden5": "Boden 5 (wie Boden 4, heller Strand)", "boden5b": "Boden 5b (wie Boden 4, sehr heller Strand)",
                "boden6": "Boden 6 (wie Boden 5, Lichter ohne Ausbrennen)"}


def boden5_bauen(name: str = BODEN5, basis: Path | None = None, ziel: Path | None = None,
                 strand: dict | None = None) -> Path:
    """Package `boden5`/`boden5b`: reflink copy of `boden4`, plus materials `sand`/`sand_feucht` with the values
    `strand` (material → parameters, default STRAND[name]) and rebuilt v1 tiles of gl_desert1/2. All other files stay
    byte-identical to `boden4`."""
    import shutil
    strand = strand or STRAND[name]
    basis = basis or vorhandenes_paket(BODEN4)
    paket = ziel or paket_ordner(name)
    if paket.exists():
        shutil.rmtree(paket)
    paket.parent.mkdir(parents=True, exist_ok=True)
    _kopie(basis, paket)
    hd = json.loads((paket / "hd.json").read_text(encoding="utf-8"))
    alt = {n: dict(LAND_MATERIALIEN[n]) for n in strand}
    try:
        for n, werte in strand.items():
            LAND_MATERIALIEN[n].update({k: tuple(v) if isinstance(v, (list, tuple)) else v for k, v in werte.items()})
            (paket / "boden" / "mat" / f"{n}.png").unlink()
        satz = LandSatz("s1")
        for n in strand:
            _material_eintragen(paket, hd, n, satz)
        alle = {**MATERIALIEN, **LAND_MATERIALIEN}
        for e in hd["boden"]:
            if e["terrain"] not in STRAND_ARTEN:
                continue
            h = e["herkunft"]
            kachel = land_kachel(e["terrain"], satz, h["seed"])
            (paket / e["datei"]).unlink()
            Image.fromarray(kachel).save(paket / e["datei"], optimize=True)
            h["parameter"]["materialien"] = {n: alle[n] for n in e["mischung"]}
            h["paket"] = name
            h["strand"] = {"materialien": {n: {k: list(v) if isinstance(v, tuple) else v for k, v in w.items()}
                                           for n, w in strand.items()}, "basis": BODEN4}
            h["parameter_sha256"] = sha(h["parameter"], h["strand"])
            h["pixel_sha256"] = hashlib.sha256(kachel.tobytes()).hexdigest()
            print(f"{name}: {e['terrain']}", flush=True)
    finally:
        for n, par in alt.items():
            LAND_MATERIALIEN[n] = par
    hd.update({"name": name, "id": name, "titel": BODEN5_TITEL.get(name, name), "quelle": f"{BAU_QUELLE}{name}"})
    hd_schreiben(paket, hd)
    quellen = sorted({{**MATERIALIEN, **LAND_MATERIALIEN}[n]["quelle"] for n in hd["boden_materialien"]})
    (paket / "LIZENZ.txt").write_text(encoding="utf-8", data=lizenz_text(name, quellen))
    return paket


# --- Winter mountains: boden7 = boden6 + Rock030 on ww_mountain1–4 and ww_flatMountain ----------------------------
# The same Rock030 structure as greenland and wasteland (boden4), colour per mountain type from TEX7 (mean of the
# 32×31 areas at (0|48|96|144, 48); flatMountain = area of mountain 2). Two versions: `boden7a` original colour
# (blue-grey), `boden7b` half desaturated (cool grey) with snow patches in the blend like the mountain meadow (small
# cushions, snow material of the tundras).
WINTERBERG_ORIG = {"ww_mountain1": (107.5, 111.1, 142.1), "ww_mountain2": (105.1, 126.7, 162.7),
                   "ww_mountain3": (125.4, 120.1, 136.5), "ww_mountain4": (114.4, 120.0, 153.8),
                   "ww_flatMountain": (105.1, 126.7, 162.7)}
WINTERBERG_MATERIAL = {"ww_mountain1": "gebirge_winter_1", "ww_mountain2": "gebirge_winter_2",
                       "ww_mountain3": "gebirge_winter_3", "ww_mountain4": "gebirge_winter_4",
                       "ww_flatMountain": "gebirge_winter_2"}
WINTERBERG = {
    "boden7a": {"titel": "Boden 7a (wie Boden 6, Winterberge Fels blaugrau)", "entsaettigen": 0.0, "schnee": None},
    "boden7b": {"titel": "Boden 7b (wie Boden 6, Winterberge Fels kühl mit Schneeflecken)", "entsaettigen": 0.5,
                "schnee": {"vorsprung": -0.3, "vielfalt": 0.1, "hoehenblende": 3.8, "wellen": BERG_WELLEN}},
    # Snow, but little enough that the mountain stays clearly readable as mining terrain. In game the shader blends by
    # height (height blend 3.8 on the heights of both materials, each with spread ~0.2), so the lead has less effect
    # than in the tile: −0.3 gave ~39 % snow in game, −1.2 ~15 % (estimated from the material heights). Snow stays in
    # the hollows of the rock.
    "boden7c": {"titel": "Boden 7c (wie Boden 6, Winterberge Fels kühl mit wenig Schnee)", "entsaettigen": 0.5,
                "schnee": {"vorsprung": -1.2, "vielfalt": 0.1, "hoehenblende": 3.8, "wellen": BERG_WELLEN}},
}


def _entsaettigt(farbe: tuple, anteil: float) -> tuple:
    """Pull a colour towards the grey of equal brightness (luma) by `anteil`."""
    luma = 0.299 * farbe[0] + 0.587 * farbe[1] + 0.114 * farbe[2]
    return tuple(round(c + (luma - c) * anteil, 1) for c in farbe)


def boden7_bauen(name: str, basis: Path | None = None, ziel: Path | None = None, cfg: dict | None = None) -> Path:
    """Package `boden7a`/`boden7b`: reflink copy of `boden6`, plus the winter mountain types (v1 tile) and their
    materials `gebirge_winter_1–4`. All other files stay byte-identical to `boden6`. `cfg` replaces WINTERBERG[name]
    (boden9: winter mountains as part of WINTERBODEN)."""
    import shutil
    cfg = cfg or WINTERBERG[name]
    abgleich = cfg.get("abgleich", GEBIRGE_ABGLEICH)
    basis = basis or vorhandenes_paket("boden6")
    paket = ziel or paket_ordner(name)
    if paket.exists():
        shutil.rmtree(paket)
    paket.parent.mkdir(parents=True, exist_ok=True)
    _kopie(basis, paket)
    hd = json.loads((paket / "hd.json").read_text(encoding="utf-8"))
    satz = LandSatz("s1", None)
    farben = {art: _entsaettigt(f, cfg["entsaettigen"]) for art, f in WINTERBERG_ORIG.items()}
    for art, mat in WINTERBERG_MATERIAL.items():
        LAND_MATERIALIEN[mat] = {"quelle": "Rock030", "farbe": _gebirge_farbe(farben[art], abgleich), "bezug": farben[art],
                                 "kontrast": 0.7, "bunt": 0.25, "relief": 0.9, "tiefe": 24.0, "ao": 1.0, "kante": 1024}
    try:
        for n in sorted(set(WINTERBERG_MATERIAL.values())) + (["schnee"] if cfg["schnee"] else []):
            if n not in hd["boden_materialien"] or n != "schnee":
                _material_eintragen(paket, hd, n, satz)
        st = STAERKEN["s1"]
        for art, mat in WINTERBERG_MATERIAL.items():
            sn = cfg["schnee"]
            mischung = {mat: 0.0, **({"schnee": sn["vorsprung"]} if sn else {})}
            ARTEN[art] = {"landschaft": "winter", "mischung": mischung, "wellen": sn["wellen"] if sn else FEIN,
                          "vielfalt": sn["vielfalt"] if sn else 0.0}
            seed = art_seed(art)
            bild = land_kachel(art, satz, seed)
            datei = f"boden/{art}.png"
            Image.fromarray(bild).save(paket / datei, optimize=True)
            par = {"staerke": st, "mischung": mischung, "materialien": {n: LAND_MATERIALIEN[n] for n in mischung},
                   "gebirge": {"originalfarbe": WINTERBERG_ORIG[art], "entsaettigen": cfg["entsaettigen"],
                               "abgleich": abgleich},
                   "schnee": cfg["schnee"], "spiel_schatten": SPIEL_SCHATTEN, "kachel": V1_KACHEL,
                   "px_pro_knoten": V1_PX_PRO_KNOTEN, "zelle": ZELLE}
            eintrag = {"terrain": art, "datei": datei, "px_pro_knoten": V1_PX_PRO_KNOTEN, "mischung": mischung,
                       "vielfalt": ARTEN[art]["vielfalt"], "kante": st["kante"],
                       "hoehenblende": sn["hoehenblende"] if sn else 0.0,
                       "herkunft": {"verfahren": "boden7-wintergebirge", "paket": name, "staerke": "s1", "seed": seed,
                                    "parameter": par, "lizenz": "ambientCG, CC0 1.0", "parameter_sha256": sha(par),
                                    "pixel_sha256": hashlib.sha256(bild.tobytes()).hexdigest()}}
            if sn:
                eintrag["wellen_knoten"] = [k for k, _ in sn["wellen"]][:3]
            hd["boden"] = [e for e in hd["boden"] if e["terrain"] != art] + [eintrag]
            del ARTEN[art]
            print(f"{name}: {art}", flush=True)
        quellen = sorted({{**MATERIALIEN, **LAND_MATERIALIEN}[n]["quelle"] for n in hd["boden_materialien"]})
    finally:
        for mat in set(WINTERBERG_MATERIAL.values()):
            LAND_MATERIALIEN.pop(mat, None)
    hd.update({"name": name, "id": name, "titel": cfg["titel"], "quelle": f"{BAU_QUELLE}{name}"})
    hd_schreiben(paket, hd)
    (paket / "LIZENZ.txt").write_text(encoding="utf-8", data=lizenz_text(name, quellen))
    return paket


# --- Winter ground: boden8 = boden7c + tundra/taiga with snow as in the original + HD ice --------------------------
# In the original the winter tundra is brown soil or rocky ground with a few moss speckles, mostly covered by snow.
# In game the shader blends the materials (terrain_hd_materials) with the fork's weight noise (waves of 8/4/2 nodes,
# HdGround.cpp WEIGHT_WAVE_NODES), which does not know the fine winter speckles (WINTER_FEIN, 0.125–0.5 nodes): this
# yields fields of pure soil, pure moss and pure snow several nodes wide. boden8 therefore gives the winter tundras
# only the pre-blended tile (no "mischung" in the entry: the fork draws the tile), with the shares of the original
# (TEX7, palette colours counted: taiga 73 % snow, tundra 1 44 %, tundra 2 7 % snow and 60 % pale rock, tundra 3 72 %
# snow + 27 % moss, tundra 4 36 % snow + moss, soil, rock; flower tundra 60 % snow). Ice (ww_ice1/2, S2 4/7, about
# 15 % of winter maps) gets its own tile from ambientCG ice instead of the upscaled original pixels; the fork's ice
# material (paleness, glitter) is still applied on top.
WINTERBODEN_MATERIALIEN = {
    # pale, stony tundra ground (original: (183,187,183), (175,175,151), (163,167,139)): small scree, little relief
    "tundra_fels": {"quelle": "Gravel043", "farbe": (150, 152, 136), "bezug": (170, 172, 152), "kontrast": 0.5,
                    "bunt": 0.2, "relief": 0.45, "tiefe": 8.0, "ao": 0.5, "kante": 1024},
    # ice of the winter lakes: slabs with light cracks, colour of the original (TEX7 (0, 109, 175)), contrast strongly
    # damped. At zoom 3, cracks with contrast 0.35 and relief 0.15 showed straight seams where the fork's cell blend
    # (hdLookup, three offset samples of the tile) switches between samples; hence 0.18 and 0.06
    "eis": {"quelle": "Ice001", "farbe": (40, 112, 170), "bezug": (0, 109, 175), "kontrast": 0.18, "bunt": 0.1,
            "relief": 0.06, "tiefe": 4.0, "ao": 0.05, "kante": 1024},
}
# Target shares per type (material → area share); winterboden_vorsprung solves for the matching leads (tile shares)
WINTERBODEN_ZIEL = {
    "ww_taiga": {"schnee": 0.75, "tundra_erde": 0.2, "tundra_fels": 0.05},
    "ww_tundra1": {"schnee": 0.5, "tundra_erde": 0.42, "tundra_fels": 0.08},
    "ww_tundra2": {"schnee": 0.22, "tundra_fels": 0.6, "tundra_erde": 0.12, "tundra_moos": 0.06},
    "ww_tundra3": {"schnee": 0.68, "tundra_moos": 0.2, "tundra_fels": 0.12},
    "ww_tundra4": {"schnee": 0.42, "tundra_moos": 0.2, "tundra_erde": 0.2, "tundra_fels": 0.18},
    "ww_tundraFlower": {"schnee": 0.62, "tundra_erde": 0.26, "tundra_fels": 0.12},
}
# Ice: boden8 in the original colour (strong blue, close to water), boden8b frosted light (pale grey-blue), so
# walkable ice stands out more clearly from water. Weak cracks
# (contrast 0.25): 0.45 showed straight seams of the fork's cells (hdLookup) in the cracks.
WINTERBODEN = {"boden8": {"titel": "Boden 8 (wie Boden 7c, Winterboden mit Schnee wie das Original, Eis)", "eis": {}},
               "boden8b": {"titel": "Boden 8b (wie Boden 8, Eis hell bereift)",
                           "eis": {"farbe": (132, 150, 178), "bezug": (124, 132, 171), "kontrast": 0.25}}}
# boden9: snow covers almost everything; soil, rock and moss appear only as small, rare speckles (fine waves of
# 0.06–0.25 nodes instead of the 0.5-node wave, which gave patches of 40–60 px at zoom 2). Snow is cooler (red and
# green −9, blue unchanged: under the warm light of the look the bright snow looked creamy), rock neutral grey instead
# of yellow-grey. Winter mountains closer to TEX7 (only a fifth towards grey instead of half, brightness 1.03 instead
# of 1.09; boden8 was L* +3–5 brighter and b* +5 less blue than the original in game), snow amount on mountains as in
# boden7c, ice as in boden8.
SPRENKEL_WELLEN = ((2, 0.05), (0.25, 0.35), (0.125, 0.4), (0.0625, 0.2))
WINTERBODEN9_ZIEL = {
    "ww_taiga": {"schnee": 0.88, "tundra_erde": 0.09, "tundra_fels": 0.03},
    "ww_tundra1": {"schnee": 0.8, "tundra_erde": 0.16, "tundra_fels": 0.04},
    "ww_tundra2": {"schnee": 0.55, "tundra_fels": 0.36, "tundra_erde": 0.06, "tundra_moos": 0.03},
    "ww_tundra3": {"schnee": 0.85, "tundra_moos": 0.07, "tundra_fels": 0.08},
    "ww_tundra4": {"schnee": 0.78, "tundra_moos": 0.08, "tundra_erde": 0.07, "tundra_fels": 0.07},
    "ww_tundraFlower": {"schnee": 0.84, "tundra_erde": 0.12, "tundra_fels": 0.04},
}
WINTERBODEN["boden9"] = {
    "titel": "Boden 9 (wie Boden 8, Schnee kühl mit feinen Sprenkeln, Winterberge näher am Original)", "eis": {},
    "ziel": WINTERBODEN9_ZIEL, "wellen": SPRENKEL_WELLEN,
    "materialien": {"schnee": {"farbe": (148, 158, 192), "bezug": (155, 168, 206)},
                    "tundra_fels": {"farbe": (146, 148, 148), "bezug": (166, 168, 170)}},
    "berg": {"titel": "Boden 9 Winterberge", "entsaettigen": 0.2, "abgleich": (1.03, 1.03, 1.03),
             "schnee": WINTERBERG["boden7c"]["schnee"]},
    "steppe": "boden6"}
WINTERBODEN["boden10"] = {**WINTERBODEN["boden9"], "titel": "Boden 10 (wie Boden 9, Steppe und Savanne in Wiesengrün mit warmem Sand)"}
EIS_ARTEN = ("ww_ice1", "ww_ice2")
# Steppe and savanna without sandy soil: the fork blends the materials of a type with fixed noise, so `sand_erde`
# (Ground054, 148/130/98) appeared as rust-brown fields in steppe and savanna. It is replaced by the light beach sand
# with the same leads, as in the original (TEX5: steppe 72 % sand, savanna 37 %). Value WINTERBODEN[name]["steppe"]:
# package whose sand values (STRAND) are used.
STEPPE_ARTEN = ("gl_steppe", "gl_savannah")
STEPPE_ERSATZ = {"sand_erde": "sand"}


def _mischanteile(mats, vorsprung: list[float], st: dict, seed: int, kante: int, pkn: float, oktaven) -> np.ndarray:
    """Area share per material of the tile that `mischen` bakes with these leads (same blend values)."""
    werte = []
    for i, (vs, m) in enumerate(zip(vorsprung, mats)):
        rng = np.random.default_rng([seed, i])
        _, h = _vormischen(*m, kante, rng)
        werte.append(vs + st["vielfalt"] * _periodisches_fbm(rng, kante, pkn, oktaven)
                     + np.float32(0.35) * (h - h.mean()))
    w = np.stack(werte, -1)
    w -= w.max(-1, keepdims=True) - np.float32(st["kante"])
    np.clip(w, 0, None, out=w)
    w /= w.sum(-1, keepdims=True)
    return w.reshape(-1, w.shape[-1]).mean(0)


def winterboden_vorsprung(art: str, satz: "LandSatz", seed: int, schritte: int = 12,
                          ziel: dict[str, float] | None = None) -> dict[str, float]:
    """Leads with which the tile of `art` hits the target shares (`ziel`, default WINTERBODEN_ZIEL). Fixed-point
    iteration on the logarithm of the shares, on a small tile; the shares hardly depend on the tile size."""
    ziel = ziel or WINTERBODEN_ZIEL[art]
    kante, pkn = V1_KACHEL // 2, V1_PX_PRO_KNOTEN / 2
    mats = []
    for n in ziel:
        m = satz.get(n, art)
        mk = round(m["farbe"].shape[0] * pkn / PX_PRO_KNOTEN)
        mats.append((np.clip(_periodisch_skalieren(m["farbe"], mk), 0, 1), _periodisch_skalieren(m["hoehe"], mk)))
    st = {**STAERKEN[satz.staerke], "vielfalt": ARTEN[art]["vielfalt"],
          **({"kante": ARTEN[art]["kante"]} if "kante" in ARTEN[art] else {})}
    vs = np.zeros(len(ziel))
    soll = np.array(list(ziel.values()))
    for _ in range(schritte):
        ist = _mischanteile(mats, list(vs), st, seed, kante, pkn, ARTEN[art]["wellen"])
        vs += 0.25 * np.log(soll / np.clip(ist, 1e-3, None))
        vs -= vs.max()
    return {n: round(float(v), 3) for n, v in zip(ziel, vs)}


def boden8_bauen(name: str = "boden8", basis: Path | None = None, ziel: Path | None = None) -> Path:
    """Package `boden8`: reflink copy of `boden7c`, plus the winter tundras and the taiga as pre-blended tiles without
    material blend (shares of the original) and ice (ww_ice1/2) as its own tile. Everything else stays byte-identical
    to boden7c. `boden9`: winter mountains rebuilt from cfg["berg"] (boden7_bauen on boden6), shares cfg["ziel"],
    waves cfg["wellen"], material colours cfg["materialien"]."""
    import shutil
    cfg = WINTERBODEN[name]
    paket = ziel or paket_ordner(name)
    if cfg.get("berg"):
        boden7_bauen(name, ziel=paket, cfg=cfg["berg"])
    else:
        basis = basis or vorhandenes_paket("boden7c")
        if paket.exists():
            shutil.rmtree(paket)
        paket.parent.mkdir(parents=True, exist_ok=True)
        _kopie(basis, paket)
    hd = json.loads((paket / "hd.json").read_text(encoding="utf-8"))
    satz = LandSatz("s1", None)
    zielanteile = cfg.get("ziel", WINTERBODEN_ZIEL)
    vorher_mat = {n: LAND_MATERIALIEN.get(n) for n in cfg.get("materialien", {})}
    LAND_MATERIALIEN.update(WINTERBODEN_MATERIALIEN)
    for n, aenderung in cfg.get("materialien", {}).items():
        LAND_MATERIALIEN[n] = {**LAND_MATERIALIEN[n], **aenderung}
    LAND_MATERIALIEN["eis"] = {**WINTERBODEN_MATERIALIEN["eis"], **cfg["eis"]}
    alt = {a: ARTEN.get(a) for a in (*zielanteile, *EIS_ARTEN)}
    st = STAERKEN["s1"]
    try:
        for art in zielanteile:
            seed = art_seed(art)
            if "wellen" in cfg:
                ARTEN[art] = {**alt[art], "wellen": cfg["wellen"]}
            mischung = winterboden_vorsprung(art, satz, seed, ziel=zielanteile[art])
            ARTEN[art] = {**ARTEN[art], "mischung": mischung}
            _kachel_eintragen(paket, hd, art, satz, seed, mischung, st, name, {"ziel": zielanteile[art]})
        for art in EIS_ARTEN:
            ARTEN[art] = {"landschaft": "winter", "mischung": {"eis": 0.0}, "wellen": FEIN, "vielfalt": 0.0}
            _kachel_eintragen(paket, hd, art, satz, 3100, {"eis": 0.0}, st, name, {})
        quellen = sorted({m["herkunft"]["quelle"] for m in hd["boden_materialien"].values()}
                         | {m["quelle"] for m in WINTERBODEN_MATERIALIEN.values()})
    finally:
        for n in WINTERBODEN_MATERIALIEN:
            LAND_MATERIALIEN.pop(n, None)
        for n, v in vorher_mat.items():
            if v is None:
                LAND_MATERIALIEN.pop(n, None)
            else:
                LAND_MATERIALIEN[n] = v
        for a, v in alt.items():
            if v is None:
                ARTEN.pop(a, None)
            else:
                ARTEN[a] = v
    if cfg.get("steppe"):
        _steppe_ohne_erde(paket, hd, name, cfg["steppe"])
    if cfg.get("steppe_neu"):
        _steppe_neu(paket, hd, name, cfg["steppe_neu"])
    if cfg.get("bergwiese_neu"):
        _steppe_neu(paket, hd, name, cfg["bergwiese_neu"])
    if cfg.get("blumen"):
        _blumen_neu(paket, hd, name, cfg["blumen"])
    hd.update({"name": name, "id": name, "titel": cfg["titel"], "quelle": f"{BAU_QUELLE}{name}"})
    hd_schreiben(paket, hd)
    (paket / "LIZENZ.txt").write_text(encoding="utf-8", data=lizenz_text(name, quellen))
    return paket


def _steppe_ohne_erde(paket: Path, hd: dict, name: str, strand: str) -> None:
    """Rebuild STEPPE_ARTEN of the package with STEPPE_ERSATZ in the blend: the entry's blend (read by the fork) and the
    v1 tile, computed with the sand values STRAND[strand] of the package's `sand` material and the lawn variant of the
    provenance (`ruhe`). Seeds stay; without replacement the tile is bit-identical to the previous one."""
    alt_mat = {n: dict(LAND_MATERIALIEN[n]) for n in STRAND[strand]}
    alt_art = {a: ARTEN[a] for a in STEPPE_ARTEN}
    try:
        for n, werte in STRAND[strand].items():
            LAND_MATERIALIEN[n].update({k: tuple(v) if isinstance(v, (list, tuple)) else v for k, v in werte.items()})
        alle = {**MATERIALIEN, **LAND_MATERIALIEN}
        for e in hd["boden"]:
            art = e["terrain"]
            if art not in STEPPE_ARTEN:
                continue
            mischung = {STEPPE_ERSATZ.get(n, n): w for n, w in ARTEN[art]["mischung"].items()}
            ARTEN[art] = {**alt_art[art], "mischung": mischung}
            h = e["herkunft"]
            # grasses in the calm-lawn variant of the package that last built the tile (boden3: variant c2)
            satz = LandSatz("s1", h.get("ruhe", {}).get("variante"))
            kachel = land_kachel(art, satz, h["seed"])
            (paket / e["datei"]).unlink()
            Image.fromarray(kachel).save(paket / e["datei"], optimize=True)
            e["mischung"] = mischung
            h["parameter"]["mischung"] = mischung
            h["parameter"]["materialien"] = {n: alle[n] for n in mischung}
            h["paket"] = name
            h["steppe"] = {"ersatz": STEPPE_ERSATZ, "sand": strand}
            h["parameter_sha256"] = sha(h["parameter"], h["steppe"])
            h["pixel_sha256"] = hashlib.sha256(kachel.tobytes()).hexdigest()
            print(f"{name}: {art} {mischung}", flush=True)
    finally:
        LAND_MATERIALIEN.update(alt_mat)
        ARTEN.update(alt_art)


# Steppe and savanna with the greenland green: the grass is the meadow grass (`gras`, `gras_dunkel`) and only gets
# thinner instead of changing colour; the sand is a warm sand of its own (`steppensand`, colour of the original sand),
# shares close to the original (TEX5: steppe 28 % grass, savanna 63 %; here 26 and 60 %). Pre-blended tile without
# material blend (the fork blends in game with fixed waves of 2–8 nodes, which would give large fields).
# Value WINTERBODEN[name]["steppe_neu"].
STEPPE_NEU = {
    "materialien": {"steppensand": {"quelle": "Ground080", "farbe": (202, 146, 94), "bezug": (195, 161, 128),
                                    "kontrast": 0.45, "bunt": 0.25, "relief": 0.45, "tiefe": 10.0, "ao": 0.25,
                                    "kante": 1024}},
    "ziel": {"gl_steppe": {"gras": 0.17, "gras_dunkel": 0.09, "steppensand": 0.74},
             "gl_savannah": {"gras": 0.37, "gras_dunkel": 0.23, "steppensand": 0.40}},
    "wellen": ((1, 0.15), (0.5, 0.3), (0.25, 0.3), (0.125, 0.25)),
}
WINTERBODEN["boden10"].update(steppe=None, steppe_neu=STEPPE_NEU)


# boden11: the sand is exactly the `sand` material of the boden9 beach (values from STRAND["boden6"], unchanged), the
# grass the meadow grass as in boden10; shares as in the original (steppe 72 % sand, savanna 37 %). The original is a
# fine pixel mix (grass as 1–3 px speckles on sand, no patches): finer waves with little weight on the large
# wavelengths and softer transitions (`kante`) let the grass thin out into the sand instead of forming dark green
# patches. a: fine blades (waves down to 0.06 nodes), b: softer transitions.
_SAND_STRAND = {**LAND_MATERIALIEN["sand"], **STRAND["boden6"]["sand"]}
_ZIEL11 = {"gl_steppe": {"gras": 0.17, "gras_dunkel": 0.11, "sand": 0.72},
           "gl_savannah": {"gras": 0.38, "gras_dunkel": 0.25, "sand": 0.37}}
STEPPE_NEU11 = {
    "a": {"materialien": {"sand": _SAND_STRAND}, "ziel": _ZIEL11, "kante": 0.4,
          "wellen": ((0.5, 0.1), (0.25, 0.2), (0.125, 0.3), (0.0625, 0.4))},
    "b": {"materialien": {"sand": _SAND_STRAND}, "ziel": _ZIEL11, "kante": 0.6,
          "wellen": ((0.5, 0.25), (0.25, 0.3), (0.125, 0.3), (0.0625, 0.15))},
}
for _n in ("boden11a", "boden11b"):
    WINTERBODEN[_n] = {**WINTERBODEN["boden9"], "steppe": None, "steppe_neu": STEPPE_NEU11[_n[-1]],
                       "titel": f"Boden 11{_n[-1]} (wie Boden 9, Steppe und Savanne aus Wiesengras und Strandsand)"}


# boden12: flower meadow with the blossoms of the original. With a `mischung` in hd.json the fork blended the flower
# meadow from the shared materials (without blossoms); the BLUETEN blossoms existed only in the v1 tile and were 2 px
# (a tenth of the original blossom).
# Original (TEX5/TEX6 at 144,0, 32×31 texels, wasteland identical): grass of meadow 1 plus 5.6 % blossom texels; per
# tile 7 crosses of 5 texels (4 pink, 2 violet, 1 yellow; darker centre, one side brighter) and 9 buds of 2 texels
# (yellow on a brown stem, pink, violet), evenly spread; winter (ww_tundraFlower) has no blossoms. Here: pre-blended
# tile without material blend (the fork draws the tile, as for steppe/savanna in boden11) from the base blend of
# meadow 1 or the wasteland pasture, with blossoms in the size, density and colours of the original, scattered
# tileably. Sizes in pixels of the v1 tile (168 px/node): one original texel is 5.25 px wide and 4.7 px high.
BLUMEN_FARBEN = {  # original colours (palette TEX5): light, medium, centre; yellow also has the stem
    "rosa": {"hell": (231, 159, 143), "mittel": (211, 131, 115), "mitte": (191, 103, 91)},
    "violett": {"hell": (191, 139, 227), "mittel": (175, 117, 201), "mitte": (159, 95, 175)},
    "gelb": {"hell": (219, 195, 87), "mittel": (207, 175, 75), "mitte": (183, 139, 55), "stiel": (159, 103, 39)},
}
BLUMEN12 = {
    "arten": {"gl_meadowFlowers": "gl_meadow1", "wl_flowerPasture": "wl_flowerPasture"},  # type → type of the base blend
    "fliese": (32 * 5.25, 31 * 4.7),            # original tile in px of the tile (width, height)
    "bluete": {"je_fliese": 7, "radius": 7.6, "farben": {"rosa": 4 / 7, "violett": 2 / 7, "gelb": 1 / 7}},
    "knospe": {"je_fliese": 9, "radius": (2.7, 4.6), "farben": {"gelb": 4 / 9, "rosa": 3 / 9, "violett": 2 / 9}},
    "abstand": {"bluete": 3.6, "knospe": 2.0},  # minimum distance in blossom radii (cross to cross, or to anything)
    "streuung": {"groesse": 0.12, "hell": 0.05},  # random ± per blossom (share)
    "licht": 0.22, "schatten": 0.28,            # brightness towards the sun, shadow of the blossom on the grass
    # Grass match (look_grass_match, greenland only): the fork multiplies the whole tile per channel by
    # 1 + g·(original mean/tile mean − 1); at 66, blue × 0.65 turned violet into grey-pink and pink into orange. The
    # blossom colours are therefore divided by this factor (hue preserved, the whole colour scaled on overflow),
    # computed from the mean of the finished tile and that of the original tile.
    "grasabgleich": {"wert": 0.66, "original_mittel": {"gl_meadowFlowers": (95.6, 134.5, 25.1)}},
}
WINTERBODEN["boden12"] = {**WINTERBODEN["boden11b"], "blumen": BLUMEN12,
                          "titel": "Boden 12 (wie Boden 11b, Blumenwiese mit Blüten wie das Original)"}
# boden13: boden12 without the pre-compensation. The fork's grass match applies the meadow tint only to the green of
# the flower meadow (hdGround::GrassMix::WithFlowers), so the blossoms keep the original colours for every value of
# look_grass_match.
BLUMEN13 = {k: v for k, v in BLUMEN12.items() if k != "grasabgleich"}
WINTERBODEN["boden13"] = {**WINTERBODEN["boden11b"], "blumen": BLUMEN13,
                          "titel": "Boden 13 (wie Boden 12, Blüten ohne Vorgleich, Grasabgleich nur aufs Gras)"}
# boden14: mountain meadow with a fine pattern for readability. With a `mischung`, gl_mountainMeadow was blended in game
# with fixed waves of 2–8 nodes (large patches). Here a pre-blended tile without material blend following boden11a
# (edge 0.4, fine waves down to 0.0625 nodes): mountain rock (`gebirge_1`, like the neighbouring mountains) with grass
# speckles from the mountain meadow grass and slightly darker moss, shares as in the original (TEX5: mountain meadow
# 24 % green, 76 % scree).
BERGWIESE14 = {"materialien": {}, "kante": STEPPE_NEU11["a"]["kante"], "wellen": STEPPE_NEU11["a"]["wellen"],
               "ziel": {"gl_mountainMeadow": {"bergwiese_gras": 0.16, "moos": 0.08, "gebirge_1": 0.76}}}
WINTERBODEN["boden14"] = {**WINTERBODEN["boden13"], "bergwiese_neu": BERGWIESE14,
                          "titel": "Boden 14 (wie Boden 13, Bergwiese als feines Gemenge aus Fels und Gras)"}
# boden14b/c: same shares, coarser weighted waves. b: the weighting of the boden4 mountain meadow (BERG_WELLEN),
# c: one step coarser (plus 1 node).
BERGWIESE14B = {**BERGWIESE14, "wellen": BERG_WELLEN}
BERGWIESE14C = {**BERGWIESE14, "wellen": ((1, 0.2), (0.5, 0.35), (0.25, 0.3), (0.125, 0.15))}
WINTERBODEN["boden14b"] = {**WINTERBODEN["boden13"], "bergwiese_neu": BERGWIESE14B,
                           "titel": "Boden 14b (wie Boden 14, Bergwiese etwas gröber)"}
WINTERBODEN["boden14c"] = {**WINTERBODEN["boden13"], "bergwiese_neu": BERGWIESE14C,
                           "titel": "Boden 14c (wie Boden 14, Bergwiese gröber)"}

# boden15a/b/c: stronger mountain character, with green only as moss so the terrain does not read as farmland.
# Original (TEX5, 31×32 texels): ochre-brown scree ~55 %, blue-grey stones ~20 %, green ~25 %. Here: no grass blades,
# green only as moss (Moss002, cushions without blades, olive grey and far less saturated than the meadow), plus light
# lichen patches (Rock030, grey ochre) and rock in two tones (ochre like the neighbouring mountains, `gebirge_1`, and
# cool blue-grey like the stones of the original). Levels: rock share and moss colour (a: 38 % rock, olive green;
# b: 52 %, grey green; c: 65 %, cool grey green). Otherwise as boden14c (waves, edge).
def _bergwiese15(moos: tuple, fels: float, flechte: float, grau: float) -> dict:
    """Configuration `bergwiese_neu`: moss (target colour `moos`), lichen, rock (share `fels`, of which `grau` cool
    blue-grey)."""
    mat = {"bergmoos": {"quelle": "Moss002", "farbe": moos, "bezug": moos, "kontrast": 1.1, "bunt": 0.12,
                        "relief": 0.7, "tiefe": 10.0, "ao": 0.6, "kante": 1024},
           "flechte": {"quelle": "Rock030", "farbe": (178, 172, 150), "bezug": (178, 172, 150), "kontrast": 0.6,
                       "bunt": 0.1, "relief": 0.5, "tiefe": 8.0, "ao": 0.6, "kante": 1024},
           "felsgrau": {"quelle": "Rock030", "farbe": (140, 136, 130), "bezug": (119, 127, 135), "kontrast": 0.7,
                        "bunt": 0.2, "relief": 0.9, "tiefe": 24.0, "ao": 1.0, "kante": 1024}}
    return {**BERGWIESE14C, "materialien": mat,
            "ziel": {"gl_mountainMeadow": {"bergmoos": round(1 - fels - flechte, 3), "flechte": flechte,
                                          "felsgrau": grau, "gebirge_1": round(fels - grau, 3)}}}


BERGWIESE15 = {"a": _bergwiese15((146, 158, 108), 0.38, 0.07, 0.12),
               "b": _bergwiese15((148, 154, 116), 0.52, 0.08, 0.18),
               "c": _bergwiese15((150, 152, 124), 0.65, 0.07, 0.24)}
for _n, _t in (("a", "Fels 38 %, Moos olivgrün"), ("b", "Fels 52 %, Moos graugrün"), ("c", "Fels 65 %, Moos kühl graugrün")):
    WINTERBODEN[f"boden15{_n}"] = {**WINTERBODEN["boden13"], "bergwiese_neu": BERGWIESE15[_n],
                                   "titel": f"Boden 15{_n} (wie Boden 13, Bergwiese als Moos mit Fels: {_t})"}
# rfrboden: the official terrain package, identical in content to boden15c (only id, name and title differ)
WINTERBODEN["rfrboden"] = {**WINTERBODEN["boden15c"], "titel": "rfrBoden"}


def blumen_orte(rng, kante: int, n: int, abstand: float, vorher: np.ndarray | None = None,
                 abstand_vorher: float = 0.0) -> np.ndarray:
    """n points on the tile (wrapping) with minimum distance `abstand` between them and `abstand_vorher` to `vorher`
    (dart throwing, evenly spread like the original, no grid). If a point cannot be placed after many throws, the
    distance shrinks slightly."""
    pkt = np.empty((0, 2)) if vorher is None else vorher.copy()
    eigen = np.zeros(len(pkt), bool)
    a = abstand
    fehl = 0
    while eigen.sum() < n:
        p = rng.uniform(0, kante, 2)
        d = np.abs(pkt - p)
        d = np.minimum(d, kante - d)
        d2 = (d ** 2).sum(1)
        grenze = np.where(eigen, a, abstand_vorher) ** 2
        if not len(pkt) or (d2 >= grenze).all():
            pkt = np.vstack([pkt, p])
            eigen = np.append(eigen, True)
            fehl = 0
        else:
            fehl += 1
            if fehl > 200:
                a *= 0.97
                fehl = 0
    return pkt[eigen]


def blume_zeichnen(out: np.ndarray, x: float, y: float, art: str, r: float, farbe: dict, drehung: float,
                    hell: float, cfg: dict, ss: int = 4) -> None:
    """Draw a blossom (5 round petals around a dark centre) or bud (ellipse, yellow with stem) at (x, y) into `out`
    (float RGB 0–1, wrapping), supersampled (ss²), lit towards the sun (SUN_LIGHT) with a short shadow away from it."""
    kante = out.shape[0]
    rx, ry = (r, r) if art == "bluete" else r
    rand = int(np.ceil(max(rx, ry) + 3))
    x0, y0 = int(np.floor(x)) - rand, int(np.floor(y)) - rand
    g = 2 * rand + 1
    o = (np.arange(g * ss) + 0.5) / ss
    gy, gx = np.meshgrid(y0 + o - y, x0 + o - x, indexing="ij")
    sonne = SUN_LIGHT[:2] / np.linalg.norm(SUN_LIGHT[:2])

    def form(dx, dy):
        """Coverage (bool) and colour (…×3) of the blossom at the sample points relative to the centre."""
        c = lambda n: np.array(farbe[n]) / 255.0  # noqa: E731
        licht = 1 + cfg["licht"] * (dx * sonne[0] + dy * sonne[1]) / max(rx, ry)
        if art == "bluete":
            mitte = np.hypot(dx, dy) < 0.3 * r
            blatt = np.zeros(dx.shape, bool)
            tiefe = np.full(dx.shape, 9.0)
            for k in range(5):
                w = drehung + 2 * np.pi * k / 5
                d = np.hypot(dx - 0.5 * r * np.cos(w), dy - 0.5 * r * np.sin(w)) / (0.5 * r)
                blatt |= d < 1
                tiefe = np.minimum(tiefe, d)
            # petal: light towards the tip, medium towards the edge (veins), dark centre
            t = np.clip(tiefe, 0, 1)[..., None]
            f = c("hell") * (1 - 0.6 * t ** 2) + c("mittel") * 0.6 * t ** 2
            f = np.where(mitte[..., None], c("mitte"), f)
            return blatt | mitte, f * licht[..., None]
        kopf = (dx / rx) ** 2 + (dy / ry) ** 2 < 1
        t = np.clip((dy / ry + 1) / 2, 0, 1)[..., None]  # 0 top, 1 bottom
        f = c("hell") * (1 - t) + c("mittel") * t
        if "stiel" in farbe:  # yellow: stem below the head
            stiel = (np.abs(dx) < 0.45 * rx) & (dy > 0.4 * ry) & (dy < 1.7 * ry)
            f = np.where((stiel & ~kopf)[..., None], c("stiel"), f)
            return kopf | stiel, f * licht[..., None]
        return kopf, f * licht[..., None]

    deck, f = form(gx, gy)
    sdx, sdy = -1.4 * sonne[0], -1.4 * sonne[1]  # shadow away from the sun
    sdeck, _ = form(gx - sdx, gy - sdy)
    reduz = lambda a: a.reshape(g, ss, g, ss, *a.shape[2:]).mean((1, 3))  # noqa: E731
    a = reduz(deck.astype(np.float32))[..., None]
    s = reduz(sdeck.astype(np.float32))[..., None]
    fm = reduz(f * deck[..., None]) / np.maximum(a, 1e-6)
    yy, xx = np.arange(y0, y0 + g) % kante, np.arange(x0, x0 + g) % kante
    feld = out[np.ix_(yy, xx)]
    feld = feld * (1 - cfg["schatten"] * s * (1 - a))
    feld = feld * (1 - a) + np.clip(fm * hell, 0, 1) * a
    out[np.ix_(yy, xx)] = feld


def blumen_vorgleich(farben: dict, faktor) -> dict:
    """Divide the blossom colours by the per-channel factor (the fork multiplies it back), preserving hue: if a channel
    exceeds 255, the whole colour is scaled."""
    f = np.asarray(faktor, np.float64)
    out = {}
    for name, rollen in farben.items():
        out[name] = {}
        for rolle, c in rollen.items():
            v = np.asarray(c, np.float64) / f
            v *= min(1.0, 255 / v.max())
            out[name][rolle] = tuple(round(float(x), 2) for x in v)
    return out


def blumen_tint(rgb: np.ndarray, original_mittel, wert: float) -> np.ndarray:
    """Per-channel factor the fork's grass match applies to the tile at `wert` (hdGround::getTint)."""
    m = rgb.reshape(-1, 3).astype(np.float64).mean(0)
    return 1 + wert * (np.asarray(original_mittel, np.float64) / m - 1)


def blumen_streuen(rgb: np.ndarray, cfg: dict, seed: int, pkn: float = V1_PX_PRO_KNOTEN,
                   farben: dict | None = None) -> np.ndarray:
    """Scatter blossoms and buds (cfg as in BLUMEN12) on a tileable terrain tile (uint8 RGB), tileable and
    deterministic (seed). Sizes apply at V1_PX_PRO_KNOTEN and scale with pkn. farben: replaces BLUMEN_FARBEN
    (blumen_vorgleich)."""
    farben = farben or BLUMEN_FARBEN
    rng = np.random.default_rng([seed, 12])
    kante = rgb.shape[0]
    s = pkn / V1_PX_PRO_KNOTEN
    fliese = cfg["fliese"][0] * s * cfg["fliese"][1] * s
    out = rgb.astype(np.float32) / 255.0
    rb = cfg["bluete"]["radius"] * s
    nb = round(cfg["bluete"]["je_fliese"] * kante * kante / fliese)
    nk = round(cfg["knospe"]["je_fliese"] * kante * kante / fliese)
    orte_b = blumen_orte(rng, kante, nb, cfg["abstand"]["bluete"] * rb)
    orte_k = blumen_orte(rng, kante, nk, cfg["abstand"]["knospe"] * rb, orte_b, cfg["abstand"]["knospe"] * rb)
    st = cfg["streuung"]
    for art, orte in (("knospe", orte_k), ("bluete", orte_b)):
        namen = list(cfg[art]["farben"])
        wahl = rng.choice(len(namen), len(orte), p=np.array(list(cfg[art]["farben"].values())))
        for (x, y), w in zip(orte, wahl):
            g = 1 + st["groesse"] * rng.uniform(-1, 1)
            r = rb * g if art == "bluete" else tuple(v * s * g for v in cfg["knospe"]["radius"])
            blume_zeichnen(out, x, y, art, r, farben[namen[w]], rng.uniform(0, 2 * np.pi),
                            1 + st["hell"] * rng.uniform(-1, 1), cfg)
    return np.clip(np.round(out * 255), 0, 255).astype(np.uint8)


def _steppe_neu(paket: Path, hd: dict, name: str, cfg: dict) -> None:
    """STEPPE_ARTEN of the package as a pre-blended tile in meadow green with warm sand (cfg as in STEPPE_NEU)."""
    alt_mat = {n: LAND_MATERIALIEN.get(n) for n in cfg["materialien"]}
    alt_art = {a: ARTEN[a] for a in cfg["ziel"]}
    LAND_MATERIALIEN.update(cfg["materialien"])
    try:
        for art, ziel in cfg["ziel"].items():
            alt = next(e for e in hd["boden"] if e["terrain"] == art)["herkunft"]
            satz = LandSatz("s1", alt.get("ruhe", {}).get("variante"))
            seed = alt["seed"]
            ARTEN[art] = {**alt_art[art], "wellen": cfg["wellen"],
                          **{k: cfg[k] for k in ("kante", "vielfalt") if k in cfg}}
            mischung = winterboden_vorsprung(art, satz, seed, ziel=ziel)
            ARTEN[art] = {**ARTEN[art], "mischung": mischung}
            st = {**STAERKEN["s1"], **({"kante": cfg["kante"]} if "kante" in cfg else {})}
            _kachel_eintragen(paket, hd, art, satz, seed, mischung, st, name, {"ziel": ziel, "steppe_neu": True})
            if "ruhe" in alt:
                next(e for e in hd["boden"] if e["terrain"] == art)["herkunft"]["ruhe"] = alt["ruhe"]
    finally:
        for n, v in alt_mat.items():
            if v is None:
                LAND_MATERIALIEN.pop(n, None)
            else:
                LAND_MATERIALIEN[n] = v
        ARTEN.update(alt_art)


def _kachel_eintragen(paket: Path, hd: dict, art: str, satz: "LandSatz", seed: int, mischung: dict, st: dict,
                      name: str, extra: dict) -> None:
    """Build the pre-blended tile of `art` and write it to hd.json as an entry without material blend (the fork draws
    the tile)."""
    bild = land_kachel(art, satz, seed)
    datei = f"boden/{art}.png"
    Image.fromarray(bild).save(paket / datei, optimize=True)
    par = {"staerke": st, "mischung": mischung, "wellen": ARTEN[art]["wellen"], "vielfalt": ARTEN[art]["vielfalt"],
           "materialien": {n: {**MATERIALIEN, **LAND_MATERIALIEN}[n] for n in mischung}, "spiel_schatten": SPIEL_SCHATTEN,
           "kachel": V1_KACHEL, "px_pro_knoten": V1_PX_PRO_KNOTEN, "zelle": ZELLE, **extra}
    eintrag = {"terrain": art, "datei": datei, "px_pro_knoten": V1_PX_PRO_KNOTEN,
               "herkunft": {"verfahren": "boden8-winterboden", "paket": name, "staerke": "s1", "seed": seed,
                            "parameter": par, "lizenz": "ambientCG, CC0 1.0", "parameter_sha256": sha(par),
                            "pixel_sha256": hashlib.sha256(bild.tobytes()).hexdigest()}}
    hd["boden"] = [e for e in hd["boden"] if e["terrain"] != art] + [eintrag]
    print(f"{name}: {art} {mischung}", flush=True)


# Blossom colours in the image (Lab, D65): hue (degrees), minimum chroma, minimum lightness. Grass lies at 115–125
# degrees, dry grass at 96 degrees with chroma 37, soil at 78 degrees with 27: both fall below the yellow limits; the
# reddish wasteland soil (147, 115, 95) has chroma 19 and falls below the pink limit.
BLUETEN_KLASSEN = {"rosa": ((10, 60), 26, 45), "violett": ((270, 370), 15, 35), "gelb": ((75, 100), 45, 62)}


def blueten_klassen(rgb: np.ndarray) -> dict[str, np.ndarray]:
    """Blossom pixels per colour (BLUETEN_KLASSEN) of an image (…×3, 0–255) as bool masks."""
    from kern_rfr.farbe import lab
    L = lab(rgb)
    h = np.degrees(np.arctan2(L[..., 2], L[..., 1])) % 360
    c = np.hypot(L[..., 1], L[..., 2])
    out = {}
    for n, ((h0, h1), cmin, lmin) in BLUETEN_KLASSEN.items():
        im_ton = ((h >= h0) & (h < h1)) | ((h + 360 >= h0) & (h + 360 < h1))
        out[n] = im_ton & (c >= cmin) & (L[..., 0] >= lmin)
    return out


def _blumen_neu(paket: Path, hd: dict, name: str, cfg: dict) -> None:
    """Flower types of the package (cfg["arten"], type → type of the base blend) as pre-blended tiles without material
    blend: base blend as in the package entry of the base type (blend, waves, variety, lawn variant `ruhe`), without
    the old blossom dots, seed of the flower type, then blumen_streuen. The entry loses `mischung` (the fork then draws
    the tile instead of the materials, which carry no blossoms)."""
    alt_art = {a: ARTEN[a] for a in cfg["arten"]}
    try:
        for art, basis in cfg["arten"].items():
            hb = next(e for e in hd["boden"] if e["terrain"] == basis)["herkunft"]
            pb = hb["parameter"]
            variante = hb.get("ruhe", {}).get("variante")
            satz = LandSatz("s1", variante)
            seed = art_seed(art)
            ARTEN[art] = {**alt_art[art], "mischung": pb["mischung"], "wellen": [tuple(w) for w in pb["wellen"]],
                          "vielfalt": pb["vielfalt"]}
            grund = land_kachel(art, satz, seed, blueten=False)
            bild = blumen_streuen(grund, cfg, seed)
            ga = cfg.get("grasabgleich", {})
            tint = None
            if art in ga.get("original_mittel", {}):
                for _ in range(2):  # the tile mean depends slightly on the blossom colours: two rounds
                    tint = blumen_tint(bild, ga["original_mittel"][art], ga["wert"])
                    bild = blumen_streuen(grund, cfg, seed, farben=blumen_vorgleich(BLUMEN_FARBEN, tint))
            datei = f"boden/{art}.png"
            (paket / datei).unlink(missing_ok=True)
            Image.fromarray(bild).save(paket / datei, optimize=True)
            par = {"basis": basis, "ruhe": variante, "mischung": pb["mischung"], "wellen": ARTEN[art]["wellen"],
                   "vielfalt": pb["vielfalt"], "staerke": STAERKEN["s1"],
                   "materialien": {n: {**MATERIALIEN, **LAND_MATERIALIEN}[n] for n in pb["mischung"]},
                   "blumen": cfg, "farben": BLUMEN_FARBEN, "kachel": V1_KACHEL, "px_pro_knoten": V1_PX_PRO_KNOTEN,
                   "vorgleich": None if tint is None else [round(float(v), 4) for v in tint]}
            eintrag = {"terrain": art, "datei": datei, "px_pro_knoten": V1_PX_PRO_KNOTEN,
                       "herkunft": {"verfahren": "boden12-blumen", "paket": name, "staerke": "s1", "seed": seed,
                                    "parameter": par, "lizenz": "ambientCG, CC0 1.0", "parameter_sha256": sha(par),
                                    "pixel_sha256": hashlib.sha256(bild.tobytes()).hexdigest()}}
            hd["boden"] = [e if e["terrain"] != art else eintrag for e in hd["boden"]]
            print(f"{name}: {art} Blüten auf {basis}", flush=True)
    finally:
        ARTEN.update(alt_art)


# --- Winter ground metrics: snow colour cast and size of non-snow patches -------------------------------------------
def _komponenten(m: np.ndarray) -> list[tuple[int, int, int]]:
    """Connected areas (4-neighbourhood) of a binary mask as (area, width, height), via runs per row and union-find
    (without scipy)."""
    eltern: list[int] = []

    def wurzel(i):
        while eltern[i] != i:
            eltern[i] = eltern[eltern[i]]
            i = eltern[i]
        return i
    laeufe = []  # (row, start, end, id)
    vorher: list[tuple[int, int, int]] = []
    for y in range(m.shape[0]):
        d = np.diff(np.concatenate(([0], m[y].astype(np.int8), [0])))
        st, en = np.flatnonzero(d == 1), np.flatnonzero(d == -1)
        jetzt = []
        j = 0
        for s, e in zip(st.tolist(), en.tolist()):
            i = len(eltern)
            eltern.append(i)
            while j < len(vorher) and vorher[j][1] <= s:
                j += 1
            k = j
            while k < len(vorher) and vorher[k][0] < e:
                a, b = wurzel(vorher[k][2]), wurzel(i)
                if a != b:
                    eltern[max(a, b)] = min(a, b)
                k += 1
            jetzt.append((s, e, i))
            laeufe.append((y, s, e, i))
        vorher = jetzt
    flaeche: dict[int, list[int]] = {}
    for y, s, e, i in laeufe:
        r = wurzel(i)
        f = flaeche.setdefault(r, [0, s, e, y, y])
        f[0] += e - s
        f[1], f[2], f[4] = min(f[1], s), max(f[2], e), y
    return [(a, x1 - x0, y1 - y0 + 1) for a, x0, x1, y0, y1 in flaeche.values()]


def winterflecken(rgb: np.ndarray, maske: np.ndarray, grenze_px: int = 40, abstand: float = 12.0,
                  block: int = 48) -> dict:
    """Winter ground metrics of an image (sRGB) within `maske` (tundra/taiga):
    - snow = pixels close to the local snow colour (Lab distance with half weight on L*, so shadow and relief stay
      snow, < `abstand`); local snow colour per block of `block` px = median of the brightest 40 % of the mask pixels
      (light and shading of the look vary across the image, a single snow colour does not separate);
    - `a`, `b`: mean a*/b* of the snow (colour cast, > 0 red or yellow);
    - `flecken`: share of the mask area in connected non-snow areas whose width or height is at least `grenze_px`
      (camouflage pattern; small speckles do not count); `nicht_schnee`: share of all non-snow pixels."""
    from kern_rfr.farbe import lab
    lb = lab(rgb)
    m = maske.astype(bool)
    gew = np.array([0.5, 1.0, 1.0])
    schnee = np.zeros(m.shape, bool)
    gueltig = np.zeros(m.shape, bool)
    for y in range(0, m.shape[0], block):
        for x in range(0, m.shape[1], block):
            mb = m[y:y + block, x:x + block]
            if mb.sum() < 0.3 * mb.size:
                continue
            pix = lb[y:y + block, x:x + block][mb]
            ref = np.median(pix[pix[:, 0] >= np.percentile(pix[:, 0], 60)], 0)
            sb = np.zeros(mb.shape, bool)
            sb[mb] = np.linalg.norm((pix - ref) * gew, axis=1) < abstand
            schnee[y:y + block, x:x + block] = sb
            gueltig[y:y + block, x:x + block] = mb
    n = int(gueltig.sum())
    if n < 100:
        return {"maske_px": n, "schnee": float("nan"), "a": float("nan"), "b": float("nan"),
                "flecken": float("nan"), "nicht_schnee": float("nan")}
    gross = sum(a for a, w, h in _komponenten(gueltig & ~schnee) if max(w, h) >= grenze_px)
    return {"maske_px": n, "schnee": round(float(schnee.sum() / n), 4),
            "a": round(float(lb[schnee, 1].mean()), 2), "b": round(float(lb[schnee, 2].mean()), 2),
            "flecken": round(gross / n, 4), "nicht_schnee": round(float(1 - schnee.sum() / n), 4)}


# --- Build by name and chain up to the official package ------------------------------------------------------------

def nach_name_bauen(v: str, ziel: Path | None = None) -> Path:
    """Build package `v` with its method (base from SUCHORTE, target ZIELORT/v)."""
    if v in RUHE_PAKETE:
        return ruhe_paket_bauen(v, ziel=ziel)
    if v == BODEN4:
        return boden4_bauen(v, ziel=ziel)
    if v in STRAND:
        return boden5_bauen(v, ziel=ziel)
    if v in WINTERBERG:
        return boden7_bauen(v, ziel=ziel)
    if v in WINTERBODEN:
        return boden8_bauen(v, ziel=ziel)
    if v in PAKETE:
        return paket_bauen(v, ziel=ziel)
    if v.startswith("boden2-") and v.removeprefix("boden2-") in STAERKEN:
        return bauen(v.removeprefix("boden2-"), ziel=ziel)
    raise KeyError(f"unbekanntes Bodenpaket {v}")


# Official terrain package: the setup builds the recipe deploy/boden/<OFFIZIELL>.json (setup.boden_rezept).
# Must match hdpaket.BODEN_OFFIZIELL and the fork's hdAssets::DEFAULT_GROUND_PACKAGE_ID (checked by a self-test).
OFFIZIELL = "rfrboden"

# Chain per official package: each link uses the previous one as base (boden9 builds on boden6, which builds on boden4 …)
KETTE = {"boden9": ("boden2", "boden3", "boden4", "boden6", "boden9"),
         "boden10": ("boden2", "boden3", "boden4", "boden6", "boden10"),
         "boden11a": ("boden2", "boden3", "boden4", "boden6", "boden11a"),
         "boden11b": ("boden2", "boden3", "boden4", "boden6", "boden11b"),
         "boden12": ("boden2", "boden3", "boden4", "boden6", "boden12"),
         "boden13": ("boden2", "boden3", "boden4", "boden6", "boden13"),
         "boden14": ("boden2", "boden3", "boden4", "boden6", "boden14"),
         "boden14b": ("boden2", "boden3", "boden4", "boden6", "boden14b"),
         "boden14c": ("boden2", "boden3", "boden4", "boden6", "boden14c"),
         **{f"boden15{n}": ("boden2", "boden3", "boden4", "boden6", f"boden15{n}") for n in "abc"},
         "rfrboden": ("boden2", "boden3", "boden4", "boden6", "rfrboden")}


def kette_bauen(name: str, arbeit: Path, melden=print) -> Path:
    """Build package `name` with its predecessors (KETTE) in `arbeit/`, resumable: a finished link has the marker
    `arbeit/<glied>.fertig` (hd.json alone proves nothing, as an overlay build copies it first). Predecessors are
    deleted afterwards. QUELLEN must be set. Returns arbeit/<name>."""
    import shutil
    global ZIELORT
    arbeit = Path(arbeit)
    arbeit.mkdir(parents=True, exist_ok=True)
    vorher = (ZIELORT, list(SUCHORTE))
    ZIELORT, SUCHORTE[:] = arbeit, [arbeit]
    try:
        glieder = KETTE[name]
        for i, g in enumerate(glieder):
            marke = arbeit / f"{g}.fertig"
            if marke.is_file() and (arbeit / g / "hd.json").is_file():
                melden(texte.m("boden.da", name=g))
                continue
            if i and not (arbeit / f"{glieder[i - 1]}.fertig").is_file():
                raise RuntimeError(texte.m("boden.vorstufe", name=glieder[i - 1]))
            marke.unlink(missing_ok=True)
            melden(texte.m("boden.bau", name=g, i=i + 1, n=len(glieder)))
            nach_name_bauen(g)
            marke.write_text("fertig\n", encoding="utf-8")
        for g in glieder[:-1]:
            shutil.rmtree(arbeit / g, ignore_errors=True)
        return arbeit / name
    finally:
        ZIELORT, SUCHORTE[:] = vorher[0], vorher[1]


def dateien_pruefsummen(paket: Path) -> dict:
    """Checksums of a terrain package: per PNG the SHA-256 of the pixels (RGBA/RGB bytes with size and mode,
    independent of zlib and PNG options), per other file (hd.json, LIZENZ.txt) the SHA-256 of the bytes. Keys are
    relative paths."""
    out = {}
    for p in sorted(Path(paket).rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(paket).as_posix()
        out[rel] = pixel_sha(p) if p.suffix == ".png" else hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def pixel_sha(p: Path) -> str:
    with Image.open(p) as im:
        im.load()
        kopf = f"{im.mode}:{im.size[0]}x{im.size[1]}:".encode()
        return hashlib.sha256(kopf + im.tobytes()).hexdigest()


# --- Terrain package recipe (no pixels) -------------------------------------------------------------------------
REZEPT_FORMAT = "rfr-boden"


def benoetigte_quellen() -> list[str]:
    """CC0 assets a material of the chain may reference (all `quelle` entries in the tables of this module)."""
    gefunden = set()

    def suchen(x):
        if isinstance(x, dict):
            if isinstance(x.get("quelle"), str):
                gefunden.add(x["quelle"])
            for v in x.values():
                suchen(v)
        elif isinstance(x, (list, tuple)):
            for v in x:
                suchen(v)
    for v in list(globals().values()):
        if isinstance(v, (dict, list, tuple)):
            suchen(v)
    return sorted(gefunden & set(CC0))


def rezept(name: str, paket: Path) -> dict:
    """Recipe of the finished package `paket` (name `name` from KETTE): chain, core, checksums of the sources (from
    QUELLEN) and `soll` per file (dateien_pruefsummen). No pixels."""
    q = benoetigte_quellen()
    return {"format": REZEPT_FORMAT, "version": 1, "id": name, "kette": list(KETTE[name]), "kern": "kern_rfr/boden.py",
            "befehl": f"kern_rfr.boden.kette_bauen({name!r}, arbeit)", "lizenz": "Sources ambientCG, CC0 1.0",
            "quelle_url": QUELLE_URL, "quellen": quellen_pruefsummen(q), "soll": dateien_pruefsummen(paket),
            "probe": _probe_art(name, paket)}


def _probe_art(name: str, paket: Path) -> dict | None:
    """Quick probe (test system): the first type the package takes over unchanged from the first chain link (a build
    of about one minute instead of the whole chain)."""
    hd = json.loads((Path(paket) / "hd.json").read_text(encoding="utf-8"))
    for e in hd.get("boden", []):
        h = e.get("herkunft", {})
        if h.get("paket") == KETTE[name][0] and h.get("verfahren") == "boden2-land" and "ruhe" not in h:
            return {"paket": KETTE[name][0], "art": e["terrain"], "datei": e["datei"]}
    return None


def quellen_fuer_art(art: str) -> list[str]:
    """CC0 assets read when building type `art` in the first chain link (materials of its blend)."""
    alle = {**MATERIALIEN, **LAND_MATERIALIEN}
    return sorted({alle[n]["quelle"] for n in ARTEN[art]["mischung"] if alle.get(n, {}).get("quelle") in CC0})


def probe_bauen(rz: dict, arbeit: Path) -> dict:
    """Build only the recipe's probe type (paket_bauen with arten=[art]) and check it against `soll`. QUELLEN must be
    set. Returns {art, datei, gleich, ist, soll}."""
    import shutil
    pr = rz["probe"]
    ziel = Path(arbeit) / "probe"
    shutil.rmtree(ziel, ignore_errors=True)
    paket_bauen(pr["paket"], ziel=ziel, arten=[pr["art"]])
    ist = pixel_sha(ziel / pr["datei"])
    return {"art": pr["art"], "datei": pr["datei"], "gleich": ist == rz["soll"].get(pr["datei"]), "ist": ist,
            "soll": rz["soll"].get(pr["datei"])}


def abgleich(rz: dict, paket: Path) -> dict:
    """Check a package against `rz["soll"]`: {gleich, abweichend [rel], fehlen [rel], extra [rel]} (hd.json included)."""
    ist = dateien_pruefsummen(paket)
    soll = rz.get("soll", {})
    return {"gleich": sum(1 for k, v in soll.items() if ist.get(k) == v), "gesamt": len(soll),
            "abweichend": sorted(k for k in soll if k in ist and ist[k] != soll[k]),
            "fehlen": sorted(set(soll) - set(ist)), "extra": sorted(set(ist) - set(soll))}


def quellen_abgleich(rz: dict) -> list[str]:
    """Sources whose maps (in QUELLEN) are missing or have different checksums than in the recipe."""
    ist = quellen_pruefsummen(list(rz.get("quellen", {})))
    return sorted(a for a, k in rz.get("quellen", {}).items() if ist.get(a) != k)
