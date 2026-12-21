"""Loading screens: the 21 images from GFX/PICS, regenerated with FLUX.2 klein at 1920×1440.

Recipe: `ladebild.json` next to the recipe head (release), or the entries with `bereich` ui under `eintraege/`
(repository); only archive name, seed and checksum of the original. Generation: original on black upscaled with Lanczos
×3 as reference, FLUX.2 klein with 4 steps at 2.7648 megapixels, then colour fidelity (coarse colour and brightness from
the original, fine detail from the model) and the hard transparency of the original."""
import json
import struct
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image

from . import lst
from .backend import comfyui
from .erzeugen import pixel_sha256

FAKTOR, MEGAPIXEL, FARB_R = 3, 2.7648, 12
VORLAGE = "flux2klein-ladebild"


def lbm_lesen(pfad: Path) -> Image.Image:
    """Image of an LBM file (IFF, form PBM, ByteRun1) as RGBA; the palette transparency colour becomes transparent."""
    d = Path(pfad).read_bytes()
    if d[:4] != b"FORM" or d[8:12] != b"PBM ":
        raise lst.LstFehler(f"{pfad}: kein LBM-Bild")
    p, teile = 12, {}
    while p + 8 <= len(d):
        n = struct.unpack(">I", d[p + 4:p + 8])[0]
        teile.setdefault(d[p:p + 4], d[p + 8:p + 8 + n])
        p += 8 + n + (n & 1)
    if not {b"BMHD", b"CMAP", b"BODY"} <= teile.keys():
        raise lst.LstFehler(f"{pfad}: LBM unvollständig")
    breite, hoehe = struct.unpack(">HH", teile[b"BMHD"][:4])
    gepackt, zeile, roh = teile[b"BMHD"][10], breite + (breite & 1), teile[b"BODY"]
    if gepackt:
        aus, i = bytearray(), 0
        while i < len(roh) and len(aus) < zeile * hoehe:
            k = roh[i]
            if k < 128:
                aus += roh[i + 1:i + 2 + k]
                i += 2 + k
            else:
                if k > 128:
                    aus += roh[i + 1:i + 2] * (257 - k)
                i += 2 if k > 128 else 1
        roh = bytes(aus)
    if len(roh) < zeile * hoehe:
        raise lst.LstFehler(f"{pfad}: LBM zu kurz")
    idx = np.frombuffer(roh, np.uint8, zeile * hoehe).reshape(hoehe, zeile)[:, :breite]
    pal = np.frombuffer(teile[b"CMAP"][:768], np.uint8).reshape(-1, 3).copy()
    pal[0] = lst.TRANSPARENT   # LBM: index 0 is transparent, as RttR reads it
    alpha = np.where((pal == lst.TRANSPARENT).all(1), 0, 255).astype(np.uint8)
    return Image.fromarray(np.dstack([pal[idx], alpha[idx]]), "RGBA")


def datei_rel(archiv: str) -> str:
    return f"GFX/PICS/{'' if archiv.startswith('setup') else 'MISSION/'}{archiv.upper()}.LBM"


def rezept_laden(ordner: Path, promptdb: Path) -> dict | None:
    """{text, eintraege: [{archiv, seed, original}]} from `ladebild.json` (release) or `eintraege/` (repository), else None."""
    f = ordner / "ladebild.json"
    if f.is_file():
        return json.loads(f.read_text(encoding="utf-8"))
    ein = []
    for g in sorted((ordner / "eintraege").glob("*/0.json")):
        e = json.loads(g.read_text(encoding="utf-8"))
        if e.get("bereich") == "ui" and e.get("vorlage") == VORLAGE:
            ein.append({"archiv": e["archiv"], "seed": e["seed"], "original": e["quelle"]["original_pixel_sha256"]})
    db = promptdb / "ladebild.json"
    if not ein or not db.is_file():
        return None
    return {"text": json.loads(db.read_text(encoding="utf-8"))["vorlagen"][VORLAGE]["text"], "eintraege": ein}


def unscharf(a: np.ndarray, r: int, n: int = 3) -> np.ndarray:
    """Gaussian approximation: n box filters (radius r), mirrored edges; a: H×W×C float."""
    for _ in range(n):
        for ax in (0, 1):
            p = [(0, 0)] * 3
            p[ax] = (r + 1, r)
            c = np.cumsum(np.pad(a, p, mode="reflect"), ax)
            k = 2 * r + 1
            a = ((c[k:] - c[:-k]) if ax == 0 else (c[:, k:] - c[:, :-k])) / k
    return a


def eingang(original: Image.Image) -> Image.Image:
    g = Image.new("RGBA", original.size, (0, 0, 0, 255))
    g.alpha_composite(original)
    return g.convert("RGB").resize((original.width * FAKTOR, original.height * FAKTOR), Image.LANCZOS)


def nachbearbeiten(roh: Image.Image, original: Image.Image) -> Image.Image:
    """Colour fidelity and transparency: HD − lowpass(HD) + lowpass(original ×3), alpha of the original without smoothing."""
    lanz = eingang(original)
    h = np.asarray(roh.convert("RGB").resize(lanz.size, Image.LANCZOS), np.float64)
    rgb = np.clip(h - unscharf(h, FARB_R) + unscharf(np.asarray(lanz, np.float64), FARB_R), 0, 255).round().astype(np.uint8)
    return Image.fromarray(np.dstack([rgb, np.asarray(original.getchannel("A").resize(lanz.size, Image.NEAREST))]), "RGBA")


def rechnen(e: dict, text: str, original: Image.Image, backend) -> Image.Image:
    puffer = BytesIO()
    eingang(original).save(puffer, "PNG")
    name = backend.hochladen(f"rfr_lade_{e['archiv']}.png", puffer.getvalue())
    png = backend.ausfuehren(comfyui.graph_flux2klein(name, text, e["seed"], f"rfr/lade_{e['archiv']}", MEGAPIXEL))
    return nachbearbeiten(Image.open(BytesIO(png)), original)


def eintrag(e: dict, original: Image.Image) -> dict:
    """Entry for hd.json (area ui)."""
    return {"archiv": e["archiv"], "datei_original": datei_rel(e["archiv"]), "index": 0, "bereich": "ui", "faktor": FAKTOR,
            "nx": 0, "ny": 0, "groesse": list(original.size), "ebenen": {"bild": f"bilder/{e['archiv']}_0_f{FAKTOR}.png"},
            "pixel_sha256": e["original"], "herkunft": {"runde": "ladebild1", "seed": e["seed"], "gruppe": "ui/ladebild"}}


def _merkmal(e: dict, text: str) -> str:
    return f"{e['archiv']}:{e['seed']}:{e['original']}:{hash_text(text)}:{FARB_R}:{MEGAPIXEL}"


def hash_text(t: str) -> str:
    import hashlib
    return hashlib.sha256(t.encode("utf-8")).hexdigest()[:16]


def bauen(rezept: dict, s2, hd_dir: Path, backend):
    """For each loading screen: read and verify the original, reuse finished results (`ladebild.json` in `hd_dir` with
    the image present), else compute. An error affects only that image (the game shows the original). `s2(rel)` returns
    the file of the S2 copy or None. Yields (index, entry, status ok|fertig|ohne_original|fehler)."""
    stand_f = hd_dir / "ladebild.json"
    try:
        stand = json.loads(stand_f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        stand = {}
    for i, e in enumerate(rezept["eintraege"]):
        m = _merkmal(e, rezept["text"])
        try:
            f = s2(datei_rel(e["archiv"]))
            o = lbm_lesen(f) if f else None
            if o is None or pixel_sha256(o) != e["original"]:
                stand.pop(e["archiv"], None)
                status = "ohne_original"
            else:
                h = eintrag(e, o)
                ziel = hd_dir / h["ebenen"]["bild"]
                if stand.get(e["archiv"], {}).get("merkmal") == m and ziel.is_file():
                    status = "fertig"
                else:
                    ziel.parent.mkdir(parents=True, exist_ok=True)
                    tmp = ziel.with_name(ziel.name + ".tmp")
                    rechnen(e, rezept["text"], o, backend).save(tmp, "PNG")
                    tmp.replace(ziel)
                    stand[e["archiv"]] = {"merkmal": m, "eintrag": h}
                    status = "ok"
        except (OSError, ValueError, RuntimeError) as x:
            status = f"fehler: {type(x).__name__}: {x}"[:200]
        hd_dir.mkdir(parents=True, exist_ok=True)
        stand_f.write_text(json.dumps(stand, indent=1) + "\n", encoding="utf-8")
        yield i, e, status


def hd_eintraege(hd_dir: Path) -> list[dict]:
    """Entries of all finished loading screens for hd.json."""
    try:
        return [x["eintrag"] for x in json.loads((hd_dir / "ladebild.json").read_text(encoding="utf-8")).values()]
    except (OSError, ValueError, KeyError):
        return []
