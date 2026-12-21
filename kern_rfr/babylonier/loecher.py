"""Holes in the source drawings: regions copied from the original game graphics are cut out and restored from S2.

Some drawings reuse parts of the original sprites pixel for pixel (for example a helmet). Such regions are distributed as
transparent holes; each hole records the original image, the offset and the pixel positions, never colours. `fuellen`
restores the holes from the player's copy of the game; the caller verifies the result against the checksum of the
complete drawing.

Search: every 3x3 block of an original image with at least three colours is a key; each identical block in a drawing
votes for (image, offset). The best candidates are compared pixel by pixel, and connected regions of at least
FLAECHE_MIN identical pixels become holes. This repeats until no such region is left.
"""
import functools
import hashlib
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image

from .. import lst

FLAECHE_MIN = 6         # minimum size of a connected region of identical pixels
FARBEN_MIN = 3          # minimum number of distinct colours in a key block
KANDIDATEN = 40         # candidates (image, offset) checked per round
LOCH = (255, 0, 143)    # transparent colour of the drawings


def flaechen(m: np.ndarray) -> list[list[tuple[int, int]]]:
    """Connected regions (8-neighbourhood) of a mask, as lists of (y, x)."""
    h, w = m.shape
    flach = m.ravel().tolist()
    seen = [False] * (h * w)
    out = []
    for i in np.flatnonzero(m).tolist():
        if seen[i]:
            continue
        st, k = [divmod(i, w)], []
        seen[i] = True
        while st:
            cy, cx = st.pop()
            k.append((cy, cx))
            for yy in (cy - 1, cy, cy + 1):
                if 0 <= yy < h:
                    for xx in (cx - 1, cx, cx + 1):
                        if 0 <= xx < w:
                            j = yy * w + xx
                            if flach[j] and not seen[j]:
                                seen[j] = True
                                st.append((yy, xx))
        out.append(k)
    return out


def originale(s2: Path) -> list[tuple[str, np.ndarray]]:
    """(name, colour field) of all colour images in ROM_BOBS.LST and JOBS.BOB; colours as 0xRRGGBB, -1 = transparent.
    Cached per file state."""
    from .grund import _datei
    stand = tuple((str(f), f.stat().st_mtime_ns, f.stat().st_size) for f in
                  (_datei(s2, "GFX", "PALETTE", "PAL5.BBM"), _datei(s2, "DATA", "CBOB", "ROM_BOBS.LST"),
                   _datei(s2, "DATA", "BOBS", "JOBS.BOB")))
    return _originale(stand)


@functools.lru_cache(maxsize=2)
def _originale(stand: tuple) -> list[tuple[str, np.ndarray]]:
    pal = lst.palette_lesen(Path(stand[0][0]))
    tr = lst.transparent_index(pal)
    key = (pal[:, 0].astype(np.int64) << 16) | (pal[:, 1].astype(np.int64) << 8) | pal[:, 2]
    out = []
    quellen = (("ROM_BOBS", lst.archiv_lesen(Path(stand[1][0]), pal)), ("JOBS", lst.bob_lesen(Path(stand[2][0]), pal)[0]))
    for name, bilder in quellen:
        for i, b in enumerate(bilder):
            if b is None or b.typ == lst.TYP_SCHATTEN:
                continue
            k = key[b.indizes]
            k[b.indizes == tr] = -1
            out.append((f"{name}:{i}", k))
    return out


def rgb_feld(p: Path) -> np.ndarray:
    """Colour field of a drawing (0xRRGGBB); the background colour (top left pixel) and LOCH are transparent (-1)."""
    a = np.asarray(Image.open(p).convert("RGB")).astype(np.int64)
    k = (a[:, :, 0] << 16) | (a[:, :, 1] << 8) | a[:, :, 2]
    bg = int(k[0, 0])
    k[(k == bg) | (k == (LOCH[0] << 16 | LOCH[1] << 8 | LOCH[2]))] = -1
    return k


def _bloecke(k: np.ndarray):
    h, w = k.shape
    for y in range(h - 2):
        for x in range(w - 2):
            b = k[y:y + 3, x:x + 3]
            if (b != -1).all() and len(np.unique(b)) >= FARBEN_MIN:
                yield y, x, b.tobytes()


class Index:
    """3x3 blocks of all original images -> [(image number, y, x)]."""

    def __init__(self, orig: list[tuple[str, np.ndarray]]):
        self.orig = orig
        self.bl: dict[bytes, list] = {}
        for n, (_, k) in enumerate(orig):
            for y, x, s in _bloecke(k):
                self.bl.setdefault(s, []).append((n, y, x))


def gleich(k: np.ndarray, o: np.ndarray, oy: int, ox: int) -> np.ndarray:
    """Mask over drawing k: pixels identical to original o at (y + oy, x + ox)."""
    m = np.zeros(k.shape, bool)
    y0, x0 = max(0, -oy), max(0, -ox)
    y1, x1 = min(k.shape[0], o.shape[0] - oy), min(k.shape[1], o.shape[1] - ox)
    if y1 > y0 and x1 > x0:
        a, b = k[y0:y1, x0:x1], o[y0 + oy:y1 + oy, x0 + ox:x1 + ox]
        m[y0:y1, x0:x1] = (a != -1) & (a == b)
    return m


def finden(k: np.ndarray, idx: Index) -> list[dict]:
    """Regions of drawing k copied from the originals: [{original, oy, ox, pixel: [[y, x], ...]}], largest first."""
    k = k.copy()
    out = []
    while True:
        stimmen = Counter()
        for y, x, s in _bloecke(k):
            for n, oy, ox in idx.bl.get(s, ()):
                stimmen[(n, oy - y, ox - x)] += 1
        best = None
        for (n, dy, dx), _ in stimmen.most_common(KANDIDATEN):
            fl = [f for f in flaechen(gleich(k, idx.orig[n][1], dy, dx)) if len(f) >= FLAECHE_MIN]
            groesse = sum(map(len, fl))
            if fl and (best is None or groesse > best[0]):
                best = (groesse, n, dy, dx, fl)
        if best is None:
            return out
        _, n, dy, dx, fl = best
        pixel = sorted(p for f in fl for p in f)
        out.append({"original": idx.orig[n][0], "oy": dy, "ox": dx, "pixel": [list(p) for p in pixel]})
        for y, x in pixel:
            k[y, x] = -1


def _palettenindex(im: Image.Image, rgb) -> int:
    pal = np.array(im.getpalette()[:768]).reshape(-1, 3)
    return int(np.where((pal == rgb).all(1))[0][0])


def _schreiben(im: Image.Image, a: np.ndarray, ziel: Path):
    neu = Image.fromarray(a, im.mode)
    if im.mode == "P":
        neu.putpalette(im.getpalette())
    ziel.parent.mkdir(parents=True, exist_ok=True)
    neu.save(ziel, format="BMP")


def ausschneiden(p: Path, loecher: list[dict], ziel: Path):
    """Write drawing p to ziel with all hole pixels set to LOCH (same image mode)."""
    im = Image.open(p)
    a = np.array(im)
    for e in loecher:
        for y, x in e["pixel"]:
            a[y, x] = LOCH if a.ndim == 3 else _palettenindex(im, LOCH)
    _schreiben(im, a, ziel)


def fuellen(p: Path, loecher: list[dict], s2_bilder: dict, ziel: Path):
    """Restore the holes of drawing p from the original images (name -> colour field as returned by `originale`)."""
    im = Image.open(p)
    a = np.array(im)
    for e in loecher:
        o = s2_bilder[e["original"]]
        for y, x in e["pixel"]:
            v = int(o[y + e["oy"], x + e["ox"]])
            rgb = ((v >> 16) & 255, (v >> 8) & 255, v & 255)
            a[y, x] = rgb if a.ndim == 3 else _palettenindex(im, rgb)
    _schreiben(im, a, ziel)
