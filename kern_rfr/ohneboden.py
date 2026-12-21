"""Original without ground (recipe stage `ohneboden`): a graphic from the 8-bit original whose ground pixels (sand,
plants) are made transparent via their palette indices, nearest-neighbour × factor, plus the original shadow scaled the
same way. No model, no GPU, no coordinates: same input, same pixels.

Used for construction sites in winter, which stand on a sand patch in the original: the scaffold stays original and
the game's terrain (snow) shows underneath.

  farben(pal, indizes)              RGB of the palette indices to remove; error if another index has the same colour
                                    (the index could then not be recovered unambiguously from the RGBA original).
  bild(rgba, pal, indizes, faktor)  RGBA original → RGBA × faktor, pixels of the indices transparent (RGBA 0).
  schatten(rgba, faktor)            original shadow × faktor (nearest neighbour, as the game shows the original).
  eintrag(r, o_bild, o_schatten, pal, ordner)
                                    one recipe entry of the block → hd.json entry, images under `ordner/bilder/`,
                                    pixel checksums {bild, schatten} for comparison with `soll`.

The RGBA original comes from the LST reader (kern_rfr/lst.py).
"""

import hashlib
from pathlib import Path

import numpy as np
from PIL import Image

VERFAHREN = "ohneboden"
FASSUNG = 1


class OhnebodenFehler(ValueError):
    pass


def pixel_sha256(a: np.ndarray) -> str:
    """Size plus raw bytes, identical to kern_rfr/winterbau.pixel_sha256."""
    return hashlib.sha256(f"{a.shape[1]}x{a.shape[0]}:".encode() + np.ascontiguousarray(a).tobytes()).hexdigest()


def farben(pal: np.ndarray, indizes) -> np.ndarray:
    """(n, 3) uint8: palette colours of the indices. If an index outside the list shares a colour with one in the list,
    keying via the RGBA original is ambiguous: OhnebodenFehler."""
    pal = np.asarray(pal, np.uint8).reshape(256, 3)
    ind = sorted({int(i) for i in indizes})
    if not ind or any(i < 0 or i > 255 for i in ind):
        raise OhnebodenFehler("indizes: Liste von Palettenindizes 0–255 nötig")
    weg = pal[ind]
    rest = np.delete(pal, ind, axis=0)
    doppelt = [i for i, c in zip(ind, weg) if (rest == c).all(1).any()]
    if doppelt:
        raise OhnebodenFehler(f"indizes {doppelt}: Farbe auch an einem anderen Palettenindex, nicht eindeutig")
    return weg


def _gross(a: np.ndarray, faktor: int) -> np.ndarray:
    return np.repeat(np.repeat(a, faktor, axis=0), faktor, axis=1)


def bild(rgba: np.ndarray, pal: np.ndarray, indizes, faktor: int) -> np.ndarray:
    """Original (H×W×4 uint8) → (H·f)×(W·f)×4: opaque pixels with a colour of the indices become RGBA 0."""
    rgba = np.asarray(rgba, np.uint8)
    weg = farben(pal, indizes)
    rgb = rgba[..., :3]
    treffer = (rgb[:, :, None, :] == weg[None, None, :, :]).all(-1).any(-1) & (rgba[..., 3] > 0)
    out = rgba.copy()
    out[treffer] = 0
    return _gross(out, int(faktor))


def schatten(rgba: np.ndarray, faktor: int) -> np.ndarray:
    return _gross(np.asarray(rgba, np.uint8), int(faktor))


def stamm(r: dict) -> str:
    z = r["ziel"]
    return f"{z['archiv']}_{z['index']}_f{int(r['faktor'])}"


def eintrag(r: dict, o_bild: np.ndarray, o_schatten: np.ndarray | None, pal: np.ndarray, ordner: Path) -> tuple[dict, dict]:
    """Recipe entry `r` of the block → (hd.json entry, {bild|schatten: pixel_sha256}). `o_bild`/`o_schatten`: RGBA of
    the originals (checksums must match r.ziel/r.schatten, else OhnebodenFehler). Writes the PNGs to `ordner/bilder/`."""
    z, f = r["ziel"], int(r["faktor"])
    if pixel_sha256(o_bild) != z["pixel_sha256"]:
        raise OhnebodenFehler(f"{r['id']}: Original weicht vom Rezept ab (pixel_sha256)")
    (Path(ordner) / "bilder").mkdir(parents=True, exist_ok=True)
    rel = f"bilder/{stamm(r)}.png"
    b = bild(o_bild, pal, r["indizes"], f)
    Image.fromarray(b, "RGBA").save(Path(ordner) / rel)
    dateien = {"bild": pixel_sha256(b)}
    e = {"archiv": z["archiv"], "datei_original": z["datei_original"], "index": z["index"], "bereich": "welt",
         "faktor": f, "nx": z["nx"], "ny": z["ny"], "groesse": z["groesse"], "ebenen": {"bild": rel},
         "pixel_sha256": z["pixel_sha256"],
         "herkunft": {"verfahren": VERFAHREN, "fassung": r.get("fassung", FASSUNG), "gruppe": r.get("gruppe"),
                      "indizes": list(r["indizes"]), "auswahl": "Original ohne Boden (kern_rfr/ohneboden.py)"}}
    s = r.get("schatten")
    if s:
        if o_schatten is None or pixel_sha256(o_schatten) != s["pixel_sha256"]:
            raise OhnebodenFehler(f"{r['id']}: Schatten {s['archiv']}/{s['index']} fehlt oder weicht ab")
        srel = f"bilder/{stamm(r)}_schatten.png"
        sb = schatten(o_schatten, f)
        Image.fromarray(sb, "RGBA").save(Path(ordner) / srel)
        dateien["schatten"] = pixel_sha256(sb)
        e["schatten"] = {**{k: s[k] for k in ("archiv", "index", "nx", "ny", "groesse", "pixel_sha256")}, "bild": srel}
    return e, dateien


def rezept_laden(ordner: Path) -> list[dict]:
    """Block `ohneboden` of the recipe in `ordner` (release: recipe/, repository: deploy/pakete/<paket>/), empty without
    the block. Small values are stored in the recipe head, larger ones in separate parts."""
    import json
    from kern_rfr import sommerbau
    idx = Path(ordner) / "index.json"
    if not idx.is_file():
        return []
    d = json.loads(idx.read_text(encoding="utf-8"))
    if VERFAHREN in (d.get("kopf") or {}):
        return list(d["kopf"][VERFAHREN] or [])
    t = (d.get("teile") or {}).get(VERFAHREN)
    return list(sommerbau._verweis(Path(ordner), t) or []) if t else []


def archive(block: list[dict] | None) -> set[str]:
    """Archives whose originals the block needs (target and shadow)."""
    out = set()
    for r in block or []:
        out.add(r["ziel"]["archiv"])
        if r.get("schatten"):
            out.add(r["schatten"]["archiv"])
    return out


def setup_eintraege(block: list[dict] | None, orig: dict, pal: np.ndarray | None, ordner: Path) -> tuple[list[dict], list[dict]]:
    """Setup: recompute all recipe entries of the block. `orig`: (archive, index) → object with `.rgba`
    (winterbau.Original). Returns (hd.json entries, reports {id, status ok|ohne_original|fehler, gleich_soll}). An error
    affects only its own entry (the game shows the original there)."""
    eintraege, berichte = [], []
    for r in block or []:
        z, s = r["ziel"], r.get("schatten")
        ob = orig.get((z["archiv"], z["index"]))
        os_ = orig.get((s["archiv"], s["index"])) if s else None
        if ob is None or pal is None or (s and os_ is None):
            berichte.append({"id": r["id"], "status": "ohne_original"})
            continue
        try:
            e, dateien = eintrag(r, ob.rgba, os_.rgba if os_ is not None else None, pal, ordner)
        except OhnebodenFehler as err:
            berichte.append({"id": r["id"], "status": "fehler", "fehler": str(err)[:300]})
            continue
        eintraege.append(e)
        soll = r.get("soll") or {}
        berichte.append({"id": r["id"], "status": "ok",
                         "gleich_soll": all(soll.get(k) == v for k, v in dateien.items()) and len(soll) == len(dateien)})
    return eintraege, berichte
