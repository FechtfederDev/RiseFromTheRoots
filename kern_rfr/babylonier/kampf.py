"""Fight images of the Babylonians (ROM_BOBS 1810-2139): attack from Spikeone's early drafts (BabSoldiers_Old), head and
cloak from his walking set. Finished images (`fertig`) replace the attack of ranks 3 and 4 and the defence of ranks 1-4.
The body of the private's defence comes from the Roman poses of the player's S2 copy in the colours of the draft
(shield and steps: abwehr.py); hit images take the flash colour of the Roman ones.

The drafts use a fixed canvas per rank; the origin (nx, ny) is part of the file name only for the numbered images and is
derived for the others from the feet against the Roman pose of the same sequence (`ursprung`).

`ITERATION` selects the rule set per rank. From iteration 4 on (`neue_regeln`) the body behind the Roman shield is
covered, the torso takes no skin colour, blades are steel, the hand on the raised sword is kept, the neck is fixed, the
Roman silhouette must be covered and no box remains below the round shield. Iteration 2 builds without these rules.
Iteration 5 differs from 4 only in the rigid cloak of ranks 2-4, which no rank built with iteration 5 uses (ranks 0/1
wear no cloak).
"""
import functools
import re
from pathlib import Path

import numpy as np

from . import abwehr, bronze
from . import grund as B
from .grund import Bild, Z, kampf_tabelle, lade_bmp, original, trans_index

ARCHIV = B.ROM_BOBS
ITERATION = {0: 5, 1: 5, 2: 2, 3: 4, 4: 4}


def neue_regeln(rang: int) -> bool:
    """Whether the rules of iteration 4 and later (see module docstring) apply to this rank."""
    return ITERATION[rang] >= 4


def natsort(p: Path):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", p.name)]


def lade_leinwand(p: Path, nx: int = 0, ny: int = 0) -> Bild:
    """Load a draft BMP without cropping: background colour (top left pixel) and transparent magenta become transparent."""
    from PIL import Image
    a = np.array(Image.open(p).convert("RGB"))
    bg = tuple(int(v) for v in a[0, 0])
    rgba = np.dstack([a, np.where((a == bg).all(2), 0, 255).astype(np.uint8)])
    return B.aus_rgb(Image.fromarray(rgba), nx, ny)


def lade_alt(p: Path) -> Bild:
    m = re.search(r"nx(-?\d+)\.ny(-?\d+)", p.name)
    return lade_leinwand(p, int(m.group(1)), int(m.group(2))) if m else lade_leinwand(p)


def folge_dateien(ordner: Path) -> list:
    """The 8 files of an attack sequence. Files are named <name>_<NN>[_<VV>].bmp (NN = step, VV = draft variant) or
    <NN>.player...; per step the file without variant wins, otherwise the lowest variant (the left sequences use _01)."""
    dat = {}
    for p in sorted(ordner.glob("*.bmp"), key=natsort):
        n = p.name.replace(" - Kopie", "")
        m = re.match(r"(\d+)\.", n)
        if m:
            dat[int(m.group(1))] = p
            continue
        m = re.match(r".*?_(\d\d)(?:_(\d\d))?\.bmp$", n) or re.match(r".*?_(\d\d)\s?\.bmp$", n)
        if not m:
            continue
        s = int(m.group(1))
        v = int(m.group(2)) if m.lastindex and m.lastindex >= 2 and m.group(2) else 0
        if s not in dat or v < dat[s][0]:
            dat[s] = (v, p)
    if dat and isinstance(next(iter(dat.values())), Path):
        return [dat[k] for k in sorted(dat)]
    return [dat[k][1] for k in sorted(dat)]


def alt_dateien(rang: int, seite: int) -> list:
    """The 8 attack images of one side: quelle/angriff/rang<N>/links (side 0) or rechts (side 1)."""
    return folge_dateien(Z.quelle / "angriff" / f"rang{rang}" / ("links", "rechts")[seite])


FUSSZEILEN = 6
# The feet of the drafts sit slightly differently from those of the Romans. The offset is calibrated on the numbered
# images of the private (side 0, known nx 15): foot centre of the Roman pose against foot centre of the draft gave 12.7
# instead of 15. Side 1 is the mirrored counterpart (canvas width - 1 - nx = 5 for the private, measured 6.1).
FUSSVERSATZ = {0: 2.3, 1: -1.1}


def fussmitte(b: Bild, zeilen: int = FUSSZEILEN):
    s = B.sil_abs(b)
    yb = max(y for _, y in s)
    return float(np.mean([x for x, y in s if y > yb - zeilen])), yb


@functools.lru_cache(maxsize=None)
def ursprung(rang: int, seite: int, pruefen: bool = False):
    """Origin (nx, ny) of the draft canvas; numbered images carry it in their name (pruefen=True computes it anyway).
    Otherwise: median over the sequence of (foot centre of the draft in canvas coordinates - foot centre of the Roman
    pose of the same sequence) plus the calibrated offset; ny from the bottom row."""
    dat = alt_dateien(rang, seite)
    if not pruefen and re.search(r"nx(-?\d+)\.ny", dat[0].name):
        b = lade_alt(dat[0])
        return b.nx, b.ny
    rom = kampf_tabelle("Romans")[rang][seite]["angriff"]
    xs, ys = [], []
    for p, rid in zip(dat, rom):
        b = lade_leinwand(p)
        cb, yb = fussmitte(Bild(b.a, 0, 0))
        cz, yz = fussmitte(original(ARCHIV, rid))
        xs.append(cb - cz)
        ys.append(yb - yz)
    return int(round(float(np.median(xs)) + FUSSVERSATZ[seite])), int(round(float(np.median(ys))))


HALS_ZEILEN = 3               # rows below the head: fixed neck from the walking set, also the neck zone of the check


# ---- Head: head of the walking set (BABS WALK) instead of the old head with Roman helmet ---------------------------
LAUF_BILD0 = 859            # private E, step 0; +48 per rank (side 1: image 868 = step 1, W)
KOPF_BILD = {0: 0, 1: 9}    # offset to the first image of the rank: side 0 (facing right), side 1 (left)
KOPF_HOEHE = [5, 5, 8, 10, 10]     # rows of the walking set head per rank (hair, helmet, plume, beard, without neck)
KOPF_VERSATZ = {0: 1, 1: -1}       # head shifted forward in the viewing direction
HAUT_ALT = (26, 27, 28, 29, 30, 31)
HAND_HELL = 31                # lightest skin tone: hand on the raised sword (lies above the new head)
# Helmet and head grey of the Roman (indices of the Roman helmets and shadows), used by the leftover check. The officer
# helmet of the walking set uses the same greys, so the check only counts pixels OUTSIDE the new head.
RING = 2
HELM_GRAU = set(range(73, 81)) | {200, 201, 202, 203, 204, 207, 208, 214, 217, 219, 220}


def kopf_sprite(rang: int, seite: int) -> Bild:
    n = LAUF_BILD0 + 48 * rang + KOPF_BILD[seite]
    b = lade_bmp(next((Z.quelle / "laufset").glob(f"{n}.*.bmp")))
    m = b.maske()
    t = int(np.where(m.any(1))[0].min())
    h = KOPF_HOEHE[rang]
    xs = np.where(m[t:t + h].any(0))[0]
    return _mit_hals(Bild(b.a[t:t + h, xs.min():xs.max() + 1].copy(), 0, 0), b.a[t + h:t + h + HALS_ZEILEN, xs.min():xs.max() + 1], m[t + h:t + h + HALS_ZEILEN, xs.min():xs.max() + 1])


def _mit_hals(k: Bild, streifen: np.ndarray, m: np.ndarray) -> Bild:
    """Head image with the neck of the walking set (HALS_ZEILEN rows below the head, same columns; cloak and background empty)."""
    h = streifen.copy()
    h[~m | np.isin(h, LILA)] = trans_index()
    k.hals = h
    return k


def komponenten(maske: np.ndarray):
    """Connected components (8-neighbourhood) as lists of (y, x), ordered by the row of their first pixel, each traversed
    depth first. Works on Python lists instead of single numpy accesses (same order, about 5x faster)."""
    h, w = maske.shape
    m = maske.ravel().tolist()
    seen = [False] * (h * w)
    out = []
    for i in np.flatnonzero(maske).tolist():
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
                            if m[j] and not seen[j]:
                                seen[j] = True
                                st.append((yy, xx))
        out.append(k)
    return out


# Body colours (tunic, cloak, armour, shield centre) do not occur in the head. The first row with >= 4 such pixels is
# the start of the torso (blades are thin lines with <= 3 pixels per row and do not count).
KOERPER = {194, 195, 196, 197, 81, 82, 83, 84, 59, 60, 61, 62, 63, 64, 65, 1, 2, 3}
KOERPER_BLAU = {194, 195, 196, 197}     # officer/general: gold helmet, cloak and armour also occur at the head, only the blue does not
HELM_GESICHT = 2             # officer/general: rows below the gold helmet that belong to the head
HALS = [3, 3, 3, 3, 3]      # rows between the bottom of the head and the start of the torso (neck, shoulders)


def kopfzone(a: np.ndarray, m: np.ndarray, rang: int):
    """Head in the old image: (top row, bottom head row, x0, x1). Torso start = first row with >= 4 body pixels; face =
    largest skin area that starts above it; the helmet is every pixel above it within the face columns (+-2, gaps of up
    to 2 rows)."""
    if rang >= 3:       # gold helmet: the topmost connected gold area (>= 6 pixels) is the helmet, plus 2 face rows below
        gold = np.isin(a, [59, 60, 61, 62, 63, 64, 65]) & m
        kg = [k for k in komponenten(gold) if len(k) >= 6]
        if kg:
            f = min(kg, key=lambda k: (min(y for y, _ in k), -len(k)))
            oben, unten = min(y for y, _ in f), max(y for y, _ in f) + HELM_GESICHT
            x_lo, x_hi = min(x for _, x in f) - 1, max(x for _, x in f) + 2
            xs = np.where(m[oben:unten + 1, max(x_lo, 0):x_hi].any(0))[0] + max(x_lo, 0)
            return oben, unten, int(xs.min()), int(xs.max())
    kz = np.isin(a, list(KOERPER if rang < 3 else KOERPER_BLAU)) & m
    rumpf = next((y for y in range(a.shape[0]) if kz[y].sum() >= (4 if rang < 3 else 3)), a.shape[0] // 2)
    haut = np.isin(a, HAUT_ALT) & m
    komp = [k for k in komponenten(haut) if len(k) >= 4 and min(y for y, _ in k) < rumpf]
    if not komp:        # helmet covers the face (officer, general): largest area without body colours above the torso
        rest = m & ~kz
        rest[rumpf:] = False
        komp = [k for k in komponenten(rest) if len(k) >= 6]
        if not komp:
            raise ValueError("kein Kopf gefunden")
    f = max(komp, key=len)
    fy0 = min(y for y, _ in f)
    fx0, fx1 = min(x for _, x in f), max(x for _, x in f)
    spalten = np.arange(max(fx0 - 2, 0), min(fx1 + 3, a.shape[1]))
    oben, leer = fy0, 0
    for y in range(fy0 - 1, -1, -1):
        if m[y, spalten].any():
            oben, leer = y, 0
        else:
            leer += 1
            if leer > 2:
                break
    unten = rumpf - HALS[rang]
    x_lo, x_hi = max(fx0 - 2, 0), min(fx1 + 3, a.shape[1])
    xs = np.where(m[oben:unten + 1, x_lo:x_hi].any(0))[0] + x_lo
    return oben, unten, int(xs.min()), int(xs.max())


def helm_reste(a: np.ndarray, ist: np.ndarray, ring: np.ndarray, sprite: np.ndarray, aus: int = 3) -> list:
    """Helmet grey in the ring around the new head, without blades: a grey component that extends more than `aus` px
    beyond the ring is a blade (or armour) and does not count."""
    grau = np.isin(a, list(HELM_GRAU)) & ist & ~sprite
    ys, xs = np.where(ring)
    y0, y1, x0, x1 = ys.min() - aus, ys.max() + aus, xs.min() - aus, xs.max() + aus
    out = []
    for k in komponenten(grau):
        if not any(ring[y, x] for y, x in k):
            continue
        if min(y for y, _ in k) < y0 or max(y for y, _ in k) > y1 or min(x for _, x in k) < x0 or max(x for _, x in k) > x1:
            continue
        out += [(int(y), int(x)) for y, x in k if ring[y, x]]
    return out


def _zone(b: Bild, rang: int, rand: int = 12):
    """Padded image and the old head zone: (a, m, (oben, unten, x0, x1), zone)."""
    pad = rand
    a = np.full((b.h + 2 * pad, b.w + 2 * pad), trans_index(), np.uint8)
    a[pad:pad + b.h, pad:pad + b.w] = b.a
    m = a != trans_index()
    pos = kopfzone(a, m, rang)
    oben, unten, x0, x1 = pos
    return a, m, pos, a[oben:unten + 1, x0:x1 + 1].copy()


def kopf_tauschen(b: Bild, rang: int, seite: int, schild=None, rand: int = 12, variante: str | None = None,
                  wahl: tuple | None = None, umhang: str = "auto"):
    """Remove the old head (helmet, face) and insert the walking set head; ranks 0/1 get a bare torso and a round shield
    (position from the draft or from `schild` = (x0, y0, x1, y1) in image coordinates). `wahl` = (candidate, dx, dy)
    fixes the walking set head (smoothed sequences, `kopf_wahl`). `umhang`: "auto" adds the cloak of ranks 2-4 if fewer
    than UMHANG_MIN pixels are present, "neu" replaces the existing one (colour transfer from the draft only yields
    scattered pixels). The cloak within the head zone is kept. Returns (image, info)."""
    pad = rand
    a, m, (oben, unten, x0, x1), zone = _zone(b, rang, rand)
    a_alt = a.copy()
    a[oben:unten + 1, x0:x1 + 1] = trans_index()
    if rang >= 2:       # cloak pixels do not belong to the head (shoulder next to the neck)
        keep = np.isin(zone, LILA)
        a[oben:unten + 1, x0:x1 + 1][keep] = zone[keep]
    if umhang == "neu" and rang >= 2:
        a[np.isin(a, LILA)] = trans_index()
    k, kx, ky = kopf_platz(zone, (oben, unten, x0, x1), rang, seite, variante or KOPF_VARIANTE, wahl)
    for yy in range(k.h):
        for xx in range(k.w):
            v = k.a[yy, xx]
            if v != trans_index():
                a[ky + yy, kx + xx] = v
    if rang >= 2 and neue_regeln(rang):       # hand on the raised sword: skin in the upper rows of the head zone that continues outside the zone is kept
        hz = np.isin(a_alt, HAUT_ALT) & m
        for kk in komponenten(hz):
            if any(not (oben <= y <= unten and x0 <= x <= x1) for y, x in kk):
                for y, x in kk:
                    if oben <= y <= unten - 2 and x0 <= x <= x1 and (a[y, x] == trans_index() or a_alt[y, x] == HAND_HELL):
                        a[y, x] = a_alt[y, x]
    for yy in range(k.hals.shape[0] if neue_regeln(rang) else 0):       # fixed neck from the walking set below the head
        for xx in range(k.hals.shape[1]):
            if k.hals[yy, xx] != trans_index() and 0 <= ky + k.h + yy < a.shape[0] and int(a[ky + k.h + yy, kx + xx]) not in LILA:
                a[ky + k.h + yy, kx + xx] = k.hals[yy, xx]
    a_vor = a.copy()
    rund = None         # round shield (ranks 0/1): no body for the span of the cover fill
    if rang in NACKT:
        rund = rumpf_umbau(a, int(unten), rang, None if schild is None else tuple(v + pad for v in schild))
        if neue_regeln(rang):
            a[a == SCHILD_PLATZ] = trans_index()        # placeholder outside the round shield: no longer part of the figure
    if rang >= 2 and (umhang == "neu" or int(np.isin(a, LILA).sum()) < UMHANG_MIN):
        umhang_ergaenzen(a, k, kx, ky, rang, seite)
    if rang >= 3:       # gold leftovers of the helmet (Roman pose, colour transfer) at head height outside the new head: remove
        kopfhoehe = np.zeros(a.shape, bool)
        kopfhoehe[max(ky, 0):ky + k.h, max(kx - 6, 0):kx + k.w + 6] = True
        gold = np.isin(a, list(range(59, 66))) & kopfhoehe
        gold[ky:ky + k.h, kx:kx + k.w] &= k.a == trans_index()
        a[gold] = trans_index()
    ist = a != trans_index()
    sprite = np.zeros_like(ist)
    sprite[ky:ky + k.h, kx:kx + k.w] = k.a != trans_index()
    ring = np.zeros_like(ist)       # ring of RING px around the new head (not below it): no helmet grey allowed here
    ring[max(ky - RING, 0):ky + k.h, max(kx - RING, 0):kx + k.w + RING] = True
    reste_px = helm_reste(a, ist, ring, sprite)
    for y, x in reste_px:           # helmet leftovers outside the detected head zone: remove, then the ring must be clean
        a[y, x] = trans_index()
    ist = a != trans_index()
    reste = len(helm_reste(a, ist, ring, sprite))
    info = {"iou_kopf": round(iou_kopf(k, kx, ky, zone, oben, x0), 3), "helm_reste": reste, "helm_entfernt": len(reste_px), "kopf": (int(oben), int(unten), x0, x1),
            "wahl": wahl, "kopf_ky": int(ky), "kopf_kx": int(kx), "umhang": int(np.isin(a, LILA).sum())}
    soll = getattr(b, "soll", None)
    sm = sl = None
    if soll is not None:        # Roman poses: every pixel of the Roman silhouette must be covered (except head rows and shield)
        sm = np.zeros(a.shape, bool)
        sm[pad:pad + b.h, pad:pad + b.w] = rom_schild(rang, soll.a, soll.maske())
        sl = np.zeros(a.shape, bool)
        sl[pad:pad + b.h, pad:pad + b.w] = soll.maske()
    elif rang in NACKT and neue_regeln(rang):         # drafts of ranks 0/1: silhouette before the rework, the old shield (frame) counts as shield
        sl = a_vor != trans_index()
        sm = np.zeros(a.shape, bool)
        bx = schild if schild is not None else schildbereich(a_vor, sl, int(unten), rang)
        if bx:
            sm[bx[1] + (pad if schild is not None else 0) - 1:bx[3] + (pad if schild is not None else 0) + 2,
               bx[0] + (pad if schild is not None else 0) - 1:bx[2] + (pad if schild is not None else 0) + 2] = True
    if sl is not None:
        info["fuell"] = {}
        info["gefuellt"] = deckung_fuellen(a, sl, sm, int(unten), rang, rund, info["fuell"])
    if umhang == "neu":         # Roman poses: loose skin (hand of the removed shield, scattered pixels) next to the figure
        a = lose_haut_entfernen(a, HAUT_ALT + (171, 172, 173))
        info["lose_haut"] = int((a != trans_index()).sum())
    if rang in NACKT and neue_regeln(rang):
        info["bruecke"] = bruecken(a, sprite)
    kz = [kk for kk in komponenten(a != trans_index()) if sprite[ky + k.h // 2, kx + k.w // 2] and (ky + k.h // 2, kx + k.w // 2) in set(kk)]
    info["hals"] = hals_messen(a, kx, ky, k)
    info["getrennt"] = int((a != trans_index()).sum() - (len(kz[0]) if kz else 0))      # figure pixels outside the head component
    return B.zuschneiden(Bild(a, b.nx + pad, b.ny + pad)), info




BRUECKE_FARBE = 172           # middle skin tone of the walking set
BRUECKE_MIN = 6               # parts of the figure from this size on (round shield, legs) must be attached to the body
BRUECKE_LUECKE = 4            # largest gap (pixels) an arm in skin colour may close; otherwise the part stays separate (reported by the check)


def bruecken(a: np.ndarray, sprite: np.ndarray) -> int:
    """Parts of the figure (without weapon parts) that are not connected to the head component and have at least
    BRUECKE_MIN px (the round shield the hand holds slightly away from the body) are joined to the main component by a
    skin line (forearm) along the shortest path; on a tie the lower row wins. Returns the pixels set."""
    t = trans_index()
    gesetzt = 0
    for _ in range(3):
        ks = komponenten(a != t)
        if not ks:
            return gesetzt
        haupt = max(ks, key=lambda kk: sum(bool(sprite[y, x]) for y, x in kk))       # component containing the head
        lose = [kk for kk in ks if kk is not haupt and len(kk) >= BRUECKE_MIN and min(max(y for y, _ in kk) - min(y for y, _ in kk), max(x for _, x in kk) - min(x for _, x in kk)) >= 2]      # not thin parts (blades)
        if not lose:
            return gesetzt
        kk = max(lose, key=len)
        best = None
        for y, x in kk:
            for yy, xx in haupt:
                d = max(abs(y - yy), abs(x - xx))
                if d <= BRUECKE_LUECKE and (best is None or (d, -max(y, yy)) < best[0]):
                    best = ((d, -max(y, yy)), (y, x), (yy, xx))
        if best is None:
            return gesetzt
        (y, x), (yy, xx) = best[1], best[2]
        n = max(abs(y - yy), abs(x - xx))
        for i in range(1, n):
            py, px = round(y + (yy - y) * i / n), round(x + (xx - x) * i / n)
            if a[py, px] == t:
                a[py, px] = BRUECKE_FARBE
                gesetzt += 1
    return gesetzt


def hals_messen(a: np.ndarray, kx: int, ky: int, k: Bild) -> tuple:
    """Neck zone: figure pixels in the HALS_ZEILEN rows below the bottom of the head, within the head columns. Returns
    (pixels, width of the widest row, empty rows between the head and the first row with pixels)."""
    t = trans_index()
    y0, x0, x1 = ky + k.h, kx, kx + k.w
    z = a[y0:y0 + HALS_ZEILEN, x0:x1] != t
    breit = max((int(np.ptp(np.where(r)[0]) + 1) if r.any() else 0 for r in z), default=0)
    frei = next((i for i, r in enumerate(z) if r.any()), HALS_ZEILEN)
    return int(z.sum()), breit, frei


FUELL_DURCHGAENGE = 2
FUELL_REICH = 8               # gap between two figure pixels (row or column) that is filled as body
GRAU_WAFFE = set(HELM_GRAU)


SPANNE_NAH = 2                # and at most this many pixels (rows and columns) next to the body: shield parts thicker than the torso stay empty
SPANNE_ZEILEN = 3             # rows above and below whose body pixels define the body span


SCHATTEN = (201, 204, 219)    # ground line below the feet


def am_koerper(kern: np.ndarray, y: int, x: int) -> bool:
    """Whether (y, x) lies within the column span of the body pixels `kern` (rows +-SPANNE_ZEILEN) and at most
    SPANNE_NAH pixels next to one of them."""
    sp = np.where(kern[max(y - SPANNE_ZEILEN, 0):y + SPANNE_ZEILEN + 1].any(0))[0]
    return bool(len(sp) and sp.min() <= x <= sp.max() and kern[max(y - SPANNE_NAH, 0):y + SPANNE_NAH + 1, max(x - SPANNE_NAH, 0):x + SPANNE_NAH + 1].any())


def im_koerper(ist: np.ndarray, kand: np.ndarray, kern: np.ndarray | None = None, a_: np.ndarray | None = None) -> np.ndarray:
    """Candidate pixels that have a figure pixel on both sides within FUELL_REICH in their row or column. With `kern`
    (body pixels without the shield the candidates lie behind) the pixel must also lie within the column span of the
    body in rows +-SPANNE_ZEILEN. The shield part beside the body (below the round shield, in front of the hips) is
    thus no body and stays empty; otherwise it would be filled as a box or as widened hips."""
    out = np.zeros_like(kand)
    if kern is not None and a_ is not None and ist.any():
        kern = kern.copy()
        for y in np.where(ist.any(1))[0][::-1]:     # the bottom rows (shadow ground line) are wider than the legs
            if not np.isin(a_[y][ist[y]], SCHATTEN).all():
                break
            kern[y] = False
    for y, x in zip(*np.where(kand)):
        if kern is not None and not am_koerper(kern, y, x):
            continue
        l = ist[y, max(x - FUELL_REICH, 0):x].any()
        r = ist[y, x + 1:x + 1 + FUELL_REICH].any()
        o = ist[max(y - FUELL_REICH, 0):y, x].any()
        u = ist[y + 1:y + 1 + FUELL_REICH, x].any()
        out[y, x] = (l and r) or (o and u)
    return out


def deckung_fuellen(a: np.ndarray, soll: np.ndarray, schild: np.ndarray, unten: int, rang: int, rund: np.ndarray | None = None,
                    stat: dict | None = None) -> int:
    """Every pixel of the Roman silhouette `soll` below the head rows (> `unten`) must be covered in the result. Missing
    pixels are filled: pixels outside the Roman shield (`schild`, player colour) always (legs and torso lost in the
    shield rework or the colour transfer); shield pixels only if they lie inside the body, i.e. have a figure pixel on
    both sides within FUELL_REICH in their row or column (torso and legs behind the shield). The rest of the shield stays
    empty (intended for ranks 2-4, round shield for ranks 0/1). Colour: nearest non-weapon pixel to the left or right in
    the row (player colour or skirt for ranks 0/1: skin), otherwise skin tone. FUELL_DURCHGAENGE passes. `rund` = round
    shield (ranks 0/1), does not count as body. `stat` (dict) receives `lauf` (longest row of filled pixels), `komp`
    (largest connected fill) and `abstand` (largest distance of a filled pixel to the nearest body pixel without
    shields): a large distance means a detached block next to the figure. Returns the number of filled pixels."""
    t = trans_index()
    gesamt = 0
    gefuellt = np.zeros(a.shape, bool)
    koerper = (a != t) & ~schild & ~(schild if rund is None else rund)
    for _ in range(FUELL_DURCHGAENGE):
        ist = a != t
        fehl = soll & ~ist
        fehl[:unten + 1] = False
        todo = [(y, x) for y, x in zip(*np.where(fehl & (~schild | im_koerper(ist, fehl & schild, ist & ~schild & ~(schild if rund is None else rund), a))))]
        if not todo:
            break
        for y, x in todo:
            v = None
            for d in (1, 2, 3, 4, 5, 6, 7, 8):
                for xx in (x - d, x + d):
                    if 0 <= xx < a.shape[1] and ist[y, xx] and int(a[y, xx]) not in GRAU_WAFFE and int(a[y, xx]) not in LILA:
                        v = int(a[y, xx])
                        break
                if v is not None:
                    break
            if v is None or v in (194, 195, 196, 197) and rang in NACKT:
                v = HAUT_NEU[29]
            a[y, x] = v
            gefuellt[y, x] = True
        gesamt += len(todo)
    if stat is not None:
        lauf = max((len(r) for row in gefuellt for r in ''.join('1' if v else ' ' for v in row).split()), default=0)
        ys, xs = np.where(gefuellt)
        ky, kx = np.where(koerper)
        stat.update(lauf=lauf, komp=max((len(k) for k in komponenten(gefuellt)), default=0),
                    abstand=max((int(np.min(np.maximum(abs(ky - y), abs(kx - x)))) for y, x in zip(ys, xs)), default=0) if len(ky) else 0)
    return gesamt


# ---- Cloak of ranks 2-4 -------------------------------------------------------------------------------------------
LILA = (81, 82, 83, 84)       # cloak (walking set and drafts)
UMHANG_MIN = 12               # fewer cloak pixels count as a missing cloak (rank 2 draft has none, Roman poses have scattered pixels)
UMHANG_SCHRITT = 2            # walking set step whose cloak (E or W) serves as template (the full cloak, 22 px)


UMHANG_REICH = 5              # the torso edge counts from this distance (pixels) behind the head centre on, weapons and arms in front do not


def _rand_hinten(a: np.ndarray, y: int, cx: float, seite: int, sperre: np.ndarray | None = None):
    """Back edge of the figure in row y: smallest (side 0, facing right) or largest (side 1) column of a figure pixel that
    starts at most UMHANG_REICH behind the head centre; None if the row is empty there."""
    z = (a[y] != trans_index()) if sperre is None else ((a[y] != trans_index()) & ~sperre[y])
    xs = np.where(z)[0]
    xs = xs[xs >= cx - UMHANG_REICH] if seite == 0 else xs[xs <= cx + UMHANG_REICH]
    return None if not len(xs) else (int(xs.min()) if seite == 0 else int(xs.max()))


def umhang_vorlage(rang: int, seite: int) -> list:
    """Cloak of the walking set (rank, side E/W) as [(dy, dx, index)]: dy from the bottom of the head, dx from the back
    edge of the figure in that row (negative = behind the back), so the cloak stays attached when the body leans."""
    n = LAUF_BILD0 + 48 * rang + UMHANG_SCHRITT * 6 + LAUF_RICHTUNG[seite][0]
    b = lade_bmp(next((Z.quelle / "laufset").glob(f"{n}.*.bmp")))
    m = b.maske()
    t = int(np.where(m.any(1))[0].min())
    h = KOPF_HOEHE[rang]
    xs = np.where(m[t:t + h].any(0))[0]
    cx, unten = (xs.min() + xs.max()) / 2, t + h
    lila = np.isin(b.a, LILA) & m
    out, letzte = [], None
    for y in range(unten, b.h):
        r = _rand_hinten(b.a, y, cx, seite, lila)
        letzte = r if r is not None else letzte
        for x in np.where(lila[y])[0]:
            if letzte is not None:
                out.append((int(y - unten), int(x - letzte), int(b.a[y, x])))
    return out


def umhang_ergaenzen(a: np.ndarray, k: Bild, kx: int, ky: int, rang: int, seite: int) -> int:
    """Draw the walking set cloak behind the body (free pixels only), per row at the back edge of the figure. Returns pixels."""
    cx, unten = kx + (k.w - 1) / 2, ky + k.h
    n, letzte = 0, {}
    for dy, dx, v in umhang_vorlage(rang, seite):
        y = int(unten + dy)
        if not 0 <= y < a.shape[0]:
            continue
        if y not in letzte:
            letzte[y] = _rand_hinten(a, y, cx, seite)
            if letzte[y] is None:       # row without body (legs): edge of the last row above
                letzte[y] = next((letzte[yy] for yy in range(y - 1, int(unten) - 1, -1) if letzte.get(yy) is not None), None)
        if letzte[y] is None:
            continue
        x = letzte[y] + dx
        if 0 <= x < a.shape[1] and a[y, x] == trans_index():
            a[y, x] = v
            n += 1
    return n


# ---- Head variants: how the head follows the pose ----------------------------------------------------------------
KOPF_VARIANTE = "a"          # fest = one walking set head per rank, a = best matching walking set head per image, b = old head recoloured,
                             # c = b plus the face rows of the walking set head
HAUT_KOPF = {26: 27, 27: 27, 28: 28, 29: 171, 30: 172, 31: 173}
LAUF_RICHTUNG = {0: (0,), 1: (3,)}     # walking set directions per facing side: E or W (the diagonal directions show the face frontally)
GESICHT_ZEILEN = 3


def kopf_kandidaten(rang: int, seite: int) -> list:
    """All walking set heads of the rank in viewing direction (8 steps x 3 directions), KOPF_HOEHE[rang] rows from the top."""
    out = []
    for schritt in range(8):
        for d in LAUF_RICHTUNG[seite]:
            b = lade_bmp(next((Z.quelle / "laufset").glob(f"{LAUF_BILD0 + 48 * rang + schritt * 6 + d}.*.bmp")))
            m = b.maske()
            t = int(np.where(m.any(1))[0].min())
            h = KOPF_HOEHE[rang]
            xs = np.where(m[t:t + h].any(0))[0]
            out.append(_mit_hals(Bild(b.a[t:t + h, xs.min():xs.max() + 1].copy(), 0, 0),
                                 b.a[t + h:t + h + HALS_ZEILEN, xs.min():xs.max() + 1], m[t + h:t + h + HALS_ZEILEN, xs.min():xs.max() + 1]))
    return out


def iou_kopf(k: Bild, kx: int, ky: int, zone: np.ndarray, oz: int, xz: int) -> float:
    """Overlap of the head silhouette with the old head zone (silhouette incl. helmet), zone origin (oz, xz) in image coordinates."""
    zm = zone != trans_index()
    km = k.a != trans_index()
    ys0, ys1 = min(ky, oz), max(ky + k.h, oz + zm.shape[0])
    xs0, xs1 = min(kx, xz), max(kx + k.w, xz + zm.shape[1])
    A = np.zeros((ys1 - ys0, xs1 - xs0), bool)
    Z = np.zeros_like(A)
    A[ky - ys0:ky - ys0 + k.h, kx - xs0:kx - xs0 + k.w] = km
    Z[oz - ys0:oz - ys0 + zm.shape[0], xz - xs0:xz - xs0 + zm.shape[1]] = zm
    return float((A & Z).sum() / max(1, (A | Z).sum()))


def gesichtsmitte(zone: np.ndarray) -> float:
    """Column of the face in the old head zone: centroid of the skin pixels in the lower rows (otherwise the zone centre)."""
    haut = np.isin(zone, HAUT_ALT)
    for y in range(zone.shape[0] - 1, -1, -1):
        pass
    unt = haut[max(zone.shape[0] - 4, 0):]
    xs = np.where(unt.any(0))[0]
    return float(xs.mean()) if len(xs) else (zone.shape[1] - 1) / 2


HELM_ALT = set(HELM_GRAU) | set(range(59, 66))     # helmet colours of the old heads (grey Roman helmet, gold helmet)
HAUT_RAMPE = [27, 28, 171, 172, 173]


def helm_rampe(kand: Bild) -> list:
    """Colours the old helmet maps to: hair or helmet of the walking set head (without skin and single pixels such as the
    eye), ordered by brightness; a bald head (rank 0) gets the skin ramp."""
    pal = B.palette()
    haut = set(HAUT_RAMPE)
    cnt = {}
    for v in kand.a[kand.maske()]:
        cnt[int(v)] = cnt.get(int(v), 0) + 1
    r = [c for c, n in cnt.items() if c not in haut and n >= 2]
    return sorted(r, key=lambda i: B.helligkeit(pal[i])) or HAUT_RAMPE


def umfaerben_kopf(zone: np.ndarray, kand: Bild) -> np.ndarray:
    """Old head in the walking set palette: skin via HAUT_KOPF, helmet colours (HELM_ALT) by brightness rank onto the hair
    or helmet ramp of the walking set head; eye and hair of the draft are kept."""
    pal = B.palette()
    ziel = helm_rampe(kand)
    quelle = sorted({int(v) for v in zone[zone != trans_index()] if int(v) in HELM_ALT}, key=lambda i: B.helligkeit(pal[i]))
    tab = dict(HAUT_KOPF)
    for j, c in enumerate(quelle):
        tab[c] = ziel[min(int(j * len(ziel) / max(len(quelle), 1)), len(ziel) - 1)]
    out = zone.copy()
    for y, x in zip(*np.where(zone != trans_index())):
        out[y, x] = tab.get(int(zone[y, x]), int(zone[y, x]))
    return out


def kopf_scores(zone: np.ndarray, pos: tuple, rang: int, seite: int) -> np.ndarray:
    """Overlap (IoU minus 0.02 per pixel of offset) of all walking set heads at the 5 x 3 offsets: shape (candidate, 5, 3),
    dx -2..2, dy -1..1 against the nominal seat (face centre of the zone, bottom of the head on the bottom of the zone)."""
    oben, unten, x0, x1 = pos
    mitte = x0 + gesichtsmitte(zone)
    kand = kopf_kandidaten_cache(rang, seite)
    S = np.zeros((len(kand), 5, 3))
    for c, k in enumerate(kand):
        for dx in range(-2, 3):
            for dy in range(-1, 2):
                kx = int(round(mitte - (k.w - 1) / 2)) + dx
                ky = unten - k.h + 1 + dy
                S[c, dx + 2, dy + 1] = iou_kopf(k, kx, ky, zone, oben, x0) - 0.02 * (abs(dx) + abs(dy))
    return S


_KAND = {}


def kopf_kandidaten_cache(rang: int, seite: int) -> list:
    if (rang, seite) not in _KAND:
        _KAND[(rang, seite)] = kopf_kandidaten(rang, seite)
    return _KAND[(rang, seite)]


def kopf_wahl(S: list, lam: float = 0.15) -> list:
    """One walking set head per side and rank for all images and a smooth offset per sequence. S: per sequence a list of
    scores (kopf_scores) of its images. The head with the largest sum of best scores wins, so beard, helmet and neck do
    not change from image to image (the neck would 'morph'). The offset (dx, dy) per image follows the overlap but only
    jumps if the gain exceeds the penalty `lam` per pixel of jump (Viterbi). Returns per sequence a list of
    (candidate, dx, dy)."""
    nc = S[0][0].shape[0]
    tot = np.zeros(nc)
    for folge in S:
        for sc in folge:
            tot += sc.reshape(nc, -1).max(1)
    c = int(tot.argmax())
    pos = [(dx, dy) for dx in range(-2, 3) for dy in range(-1, 2)]
    out = []
    for folge in S:
        W = np.array([sc[c].reshape(-1) for sc in folge])          # (images, 15)
        pen = np.array([[lam * (abs(p[0] - q[0]) + abs(p[1] - q[1])) for q in pos] for p in pos])
        best, back = W[0].copy(), []
        for t in range(1, len(W)):
            tr = best[:, None] - pen                                # from p to q
            back.append(tr.argmax(0))
            best = tr.max(0) + W[t]
        j = int(best.argmax())
        pfad = [j]
        for bk in reversed(back):
            j = int(bk[j])
            pfad.append(j)
        out.append([(c, *pos[j]) for j in reversed(pfad)])
    return out


def kopf_platz(zone: np.ndarray, pos: tuple, rang: int, seite: int, variante: str, wahl: tuple | None = None):
    """(head image, kx, ky) for the variant. pos = (oben, unten, x0, x1) of the old zone; `wahl` = (candidate, dx, dy) fixes
    the walking set head and its offset for variant "a"."""
    oben, unten, x0, x1 = pos
    mitte = x0 + gesichtsmitte(zone)
    fest = kopf_sprite(rang, seite)
    if variante == "fest":
        return fest, int(round((x0 + x1) / 2 - (fest.w - 1) / 2)) + KOPF_VERSATZ[seite], unten - fest.h + 1
    if variante == "a" and wahl is not None:
        c, dx, dy = wahl
        k = kopf_kandidaten_cache(rang, seite)[c]
        return k, int(round(mitte - (k.w - 1) / 2)) + dx, unten - k.h + 1 + dy
    if variante == "a":
        best = None
        for k in kopf_kandidaten(rang, seite):
            for dx in range(-2, 3):
                for dy in range(-1, 2):
                    kx = int(round(mitte - (k.w - 1) / 2)) + dx
                    ky = unten - k.h + 1 + dy
                    sc = iou_kopf(k, kx, ky, zone, oben, x0) - 0.02 * (abs(dx) + abs(dy))
                    if best is None or sc > best[0]:
                        best = (sc, k, kx, ky)
        return best[1], best[2], best[3]
    zn = umfaerben_kopf(zone, fest)
    if variante == "c":
        zn = zn.copy()
        gz = fest.a[-GESICHT_ZEILEN:]
        kx = int(round(mitte - (fest.w - 1) / 2))
        for yy in range(GESICHT_ZEILEN):
            for xx in range(fest.w):
                v = gz[yy, xx]
                yz, xz = zn.shape[0] - GESICHT_ZEILEN + yy, kx - x0 + xx
                if v != trans_index() and 0 <= yz < zn.shape[0] and 0 <= xz < zn.shape[1]:
                    zn[yz, xz] = v
    return Bild(zn, 0, 0), x0, oben


# ---- Ranks 0/1: bare torso and round shield of the walking set instead of blue tunic and diamond shield -------------
NACKT = (0, 1)                        # ranks without armour: skin torso, round shield as in the walking set
SCHILD_KERN = {194, 195}              # dark blue (shield), the tunic is 196
GOLD = (1, 2, 3)
SCHILD_RAND = set(range(73, 81)) | {200, 201, 207, 208, 214, 217, 219, 220}
SCHILD_BILD0 = 862                    # walking set image of the round shield (private, W); +48 per rank
SCHILD_BOX = (15, 6, 24, 15)          # crop (x0, y0, x1, y1) of the round shield in that image
SCHILD_PLATZ = 150                    # placeholder colour for shield pixels of a Roman pose (occurs in no detection group)
SCHILD_MIN = (4, 7)                   # minimum width/height of the shield for narrow drafts (shield seen from the side)
KLINGE_UMFAERBUNG = {194: 214, 195: 208}     # blue blade (rank 0) -> steel as in the walking set
HAUT_NEU = {26: 27, 27: 27, 28: 28, 29: 171, 30: 172, 31: 173}   # arms and legs in the skin tone of the walking set
TON_RUMPF = (171, 28, 27)             # torso light/mid/dark (light from the top left)
FUSS_ZEILEN = 2
ROCK_ZEILEN = 3                       # height of the skirt (apron) below the belt


def schild_rund(rang: int) -> Bild:
    b = lade_bmp(next((Z.quelle / "laufset").glob(f"{SCHILD_BILD0 + 48 * rang}.*.bmp")))
    x0, y0, x1, y1 = SCHILD_BOX
    h, w = y1 - y0, x1 - x0
    a = np.full((h, w), trans_index(), np.uint8)
    for y in range(h):
        for x in range(w):
            if (x - (w - 1) / 2) ** 2 + (y - (h - 1) / 2) ** 2 <= (w / 2) ** 2 and b.a[y0 + y, x0 + x] != trans_index():
                a[y, x] = b.a[y0 + y, x0 + x]
    return Bild(a, 0, 0)


def schildbereich(a: np.ndarray, m: np.ndarray, unten: int, rang: int):
    """Bounding box (x0, y0, x1, y1) of the old shield below the head, or None. Core = dark blue (and gold); rank 1:
    components with gold are shield. Rank 0: the sword is blue as well; a component is dropped if it extends over the
    shoulder or lies above it (top row <= bottom of the head) or is wider than high."""
    yb = int(np.where(m.any(1))[0].max())
    kern = np.isin(a, list(SCHILD_KERN) + (list(GOLD) if rang == 1 else [])) & m
    kern[:unten + 1] = False
    kern[yb - FUSS_ZEILEN + 1:] = False
    boxen = []
    for k in komponenten(kern):
        ys, xs = [y for y, _ in k], [x for _, x in k]
        h, w = max(ys) - min(ys) + 1, max(xs) - min(xs) + 1
        if len(k) < 5:
            continue
        if rang == 1 and not any(a[y, x] in GOLD for y, x in k):
            continue
        if rang == 0 and (min(ys) <= unten or w > h):
            continue
        boxen.append((min(xs), min(ys), max(xs), max(ys)))
    if not boxen:
        return None
    return (min(b[0] for b in boxen), min(b[1] for b in boxen), max(b[2] for b in boxen), max(b[3] for b in boxen))


def rumpf_umbau(a: np.ndarray, unten: int, rang: int, schild=None):
    """Modify `a` (indexed image with the walking set head): remove the shield, add the round shield, tunic between head
    and belt -> skin (torso), arms and legs in the skin tone of the walking set, blue blade leftovers -> steel. The skirt
    (tunic below the belt) stays blue."""
    t = trans_index()
    m = a != t
    box = schild if schild is not None else schildbereich(a, m, unten, rang)
    yb = int(np.where(m.any(1))[0].max())
    # belt: row with the most belt pixels (index 40) below the neck, the lowest one on a tie
    gz = [(int((a[y] == 40).sum()), y) for y in range(unten + 2, yb - FUSS_ZEILEN)]
    gz = [g for g in gz if g[0] > 0]
    guertel = max(gz)[1] if gz else yb - 6
    schild_px = np.zeros_like(m)
    if box:
        x0, y0, x1, y1 = box
        schild_px[max(y0 - 1, 0):y1 + 2, max(x0 - 1, 0):x1 + 2] = True
        schild_px &= m & (np.isin(a, list(SCHILD_KERN) + list(GOLD) + list(SCHILD_RAND) + [196, SCHILD_PLATZ]))
        schild_px[yb - FUSS_ZEILEN + 1:] = False
        schild_px[:unten + 1] = False
    torso = np.zeros_like(m)
    kern = m & ~schild_px
    for y in range(unten + 1, guertel):
        torso[y] = m[y] & ((a[y] == 196) | schild_px[y] | np.isin(a[y], list(SCHILD_KERN) + [197]))
        # shield pixels belong to the torso only if body is next to them (long Roman shield: otherwise a skin block beside the figure)
        for x in np.where(torso[y] & schild_px[y])[0]:
            torso[y, x] = am_koerper(kern, y, int(x))
    # small grey leftovers of the shield rim (<= 3 pixels) in the torso area belong to the torso, blades are longer
    rest = np.isin(a, list(SCHILD_RAND)) & m & ~schild_px
    rest[:unten + 1] = False
    rest[guertel:] = False
    for k in komponenten(rest):
        if len(k) <= 3:
            for y, x in k:
                torso[y, x] = True
    rock = m & (a == 196)
    rock[:guertel] = False
    haut = np.isin(a, list(HAUT_NEU)) & m
    # blade leftovers (dark blue outside the shield): steel; skin and skirt are set afterwards
    klinge = np.isin(a, list(KLINGE_UMFAERBUNG)) & m & ~schild_px
    out = a.copy()
    for y, x in zip(*np.where(klinge)):
        out[y, x] = KLINGE_UMFAERBUNG[int(a[y, x])]
    for y, x in zip(*np.where(haut)):
        out[y, x] = HAUT_NEU[int(a[y, x])]
    silhouette = m.copy()
    # remove the shield (rim, gold, core within the area); the space goes to the torso or the skirt
    # skirt: below the belt only the blue where the body's skirt is stays from the shield (skirt columns, a few rows).
    # The rest of the old shield (long Roman shields reach below the belt) becomes empty, otherwise a box would remain.
    rock0 = m & (a == 196) & ~schild_px
    rock0[:guertel] = False
    rock0[guertel + ROCK_ZEILEN:] = False
    sp_rock = np.where(rock0.any(0))[0]
    for y, x in zip(*np.where(schild_px)):
        im_rock = guertel <= y < guertel + ROCK_ZEILEN and len(sp_rock) and sp_rock.min() <= x <= sp_rock.max()
        out[y, x] = 196 if im_rock else t
    for y, x in zip(*np.where(torso)):
        out[y, x] = TON_RUMPF[0]        # shaded towards the edge below
    tmask = torso.copy()
    if box:
        x0, y0, x1, y1 = box
        sp = schild_rund(rang)
        bw, bh = x1 - x0 + 1, y1 - y0 + 1
        tw, th = int(np.clip(bw, SCHILD_MIN[0], sp.w)), int(np.clip(bh, SCHILD_MIN[1], sp.h))
        ix, iy = (np.arange(tw) * sp.w / tw).astype(int), (np.arange(th) * sp.h / th).astype(int)
        s = sp.a[np.ix_(iy, ix)]
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        sx, sy = int(round(cx - (tw - 1) / 2)), int(round(cy - (th - 1) / 2))
        # torso edge below the shield: gaps in the torso are hidden by the shield; shade the torso only where visible
        sm = np.zeros_like(m)
        for yy in range(th):
            for xx in range(tw):
                if s[yy, xx] != t and 0 <= sy + yy < a.shape[0] and 0 <= sx + xx < a.shape[1]:
                    sm[sy + yy, sx + xx] = True
        # shade the torso
        for y, x in zip(*np.where(tmask)):
            out[y, x] = TON_RUMPF[_schatten(silhouette & ~sm | tmask, y, x)]
        for y, x in zip(*np.where(sm)):
            out[y, x] = s[y - sy, x - sx]
    else:
        for y, x in zip(*np.where(tmask)):
            out[y, x] = TON_RUMPF[_schatten(silhouette, y, x)]
    for y, x in zip(*np.where(rock & ~schild_px)):
        out[y, x] = 196
    for y, x in zip(*np.where(np.isin(out, list(GOLD)) & m)):      # gold leftovers of the old shield (foot, Roman transfer)
        out[y, x] = HAUT_NEU[29]
    a[:] = out
    return sm if box else None


def _schatten(m: np.ndarray, y: int, x: int) -> int:
    H, W = m.shape
    frei = lambda yy, xx: not (0 <= yy < H and 0 <= xx < W and m[yy, xx])  # noqa: E731
    if frei(y + 1, x) or frei(y, x + 1):
        return 2
    if frei(y - 1, x) or frei(y, x - 1):
        return 0
    return 1


# ---- Gaps (defence, hit): Roman pose as shape, colours and look from the old draft ---------------------------------
SPIELER_ROM = (128, 129, 130, 131)
SCHILD_RAND_ROM = (75, 76, 77, 78, 79, 193, 206)     # rim of the long Roman shield in the poses of ranks 0/1
def rom_schild(rang: int, a: np.ndarray, maske: np.ndarray) -> np.ndarray:
    """Pixels of the Roman shield in a Roman pose: player colour, for ranks 0/1 the whole rectangle around it (rim, boss and
    grip belong to the shield, not to the body)."""
    sm = np.isin(a, SPIELER_ROM) & maske
    if rang in NACKT and sm.any():
        dil = np.pad(sm, 2)         # player colour is split into columns by the rim (78): components of the mask dilated by 2 px
        dil = sum(np.roll(np.roll(dil, dy, 0), dx, 1) for dy in (-1, 0, 1) for dx in (-1, 0, 1)) > 0
        gross = max(komponenten(dil[2:-2, 2:-2]), key=lambda k: int(sm[tuple(np.array(k).T)].sum()))       # the shield, not the helmet plume
        gross = [(y, x) for y, x in gross if sm[y, x]]
        ys, xs = np.array([y for y, _ in gross]), np.array([x for _, x in gross])
        sm = np.zeros_like(maske)
        sm[max(ys.min() - 1, 0):ys.max() + 2, max(xs.min() - 1, 0):xs.max() + 2] = True
        sm &= maske
    return sm
SPENDER_SCHRITT = 0            # draft image whose colours are transferred onto the Roman pose (base stance, head matches)
# Finished attack images use the walking set palette; the defence rework (head zone, torso, skin) expects the palette of
# the drafts. The donor is mapped by role and brightness: skin, gold, and the silver helmet of the officer (only above
# the shoulders, the silver armour of the torso stays).
ROM_HAUT = (28, 29, 30, 31, 39, 44, 47, 188)   # skin indices of the Roman poses
HAUT_ROM_SCHILD = ROM_HAUT + (27,)             # plus the skin tone of the hand on the shield
ZEILENGEWICHT = 3.0
KLINGE_STAHL = 208


def fertig(ids: list) -> list[Path] | None:
    """The finished images of one sequence (`quelle/fertig/rom_bobs.lst/<id>.player...bmp`), None unless all are there."""
    ordner = Z.quelle / "fertig" / "rom_bobs.lst"
    dat = [next(iter(sorted(ordner.glob(f"{i}.*.bmp"))), None) for i in ids]
    return dat if all(dat) else None


def alt_bild(rang: int, seite: int, i: int) -> Bild:
    b = lade_alt(alt_dateien(rang, seite)[i])
    if b.nx == 0 and b.ny == 0:
        nx, ny = ursprung(rang, seite)
        b = Bild(b.a, nx, ny)
    return b


LOSE_MAX = 8                   # largest area of a loose leftover (hand of the Roman shield)


def lose_haut_entfernen(a: np.ndarray, farben=None) -> np.ndarray:
    """Remove connected components (8-neighbourhood) other than the largest that consist only of skin colours and have at
    most LOSE_MAX pixels: the hand that held the Roman shield floats beside the figure once the shield is removed.
    Weapons (grey, gold) stay. Does not modify `a`, returns a copy."""
    farben = farben or (ROM_HAUT + HAUT_ALT + (171, 172, 173))
    a = a.copy()
    ks = sorted(komponenten(a != trans_index()), key=len, reverse=True)
    for k in ks[1:]:
        if len(k) <= LOSE_MAX and all(int(a[y, x]) in farben for y, x in k):
            for y, x in k:
                a[y, x] = trans_index()
    return a


def roemer_soll(rang: int, form: Bild) -> Bild:
    """Roman silhouette the pose must cover: for ranks without the Roman shield without the hand that held it (loose skin
    leftover after removing the shield, `lose_haut_entfernen`). If the hand were covered too, it would remain as pixels
    outside the body next to the figure (hips too wide)."""
    sm = np.isin(form.a, SPIELER_ROM) & form.maske()
    if not sm.any():
        return form
    a0 = form.a.copy()
    a0[sm] = trans_index()
    a1 = lose_haut_entfernen(a0)
    a0 = form.a.copy()
    a0[(a1 == trans_index()) & ~sm] = trans_index()
    return Bild(a0, form.nx, form.ny)


def luecke_vor(rang: int, seite: int, rid: int) -> tuple:
    """Pose from the Roman image `rid`, colours from the draft (step SPENDER_SCHRITT), before the head and torso rework.
    Returns (image, shield frame or None)."""
    form = original(ARCHIV, rid)
    form0 = form
    sm = np.isin(form.a, SPIELER_ROM) & form.maske()       # Roman shield (player colour)
    if rang not in NACKT and sm.any():                    # ranks without shield: take the shield out of the pose
        a0 = form.a.copy()
        a0[sm] = trans_index()
        a0 = lose_haut_entfernen(a0)
        for _ in range(2 if neue_regeln(rang) else 0):      # body behind the shield (torso, legs) is kept
            f = im_koerper(a0 != trans_index(), sm & (a0 == trans_index()), a0 != trans_index(), a0)
            a0[f] = 196
        form = Bild(a0, form.nx, form.ny)
    spender = alt_bild(rang, seite, SPENDER_SCHRITT)
    farbig = B.uebertragen(form, spender, zeilengewicht=ZEILENGEWICHT, haut={v: 29 for v in ROM_HAUT}, haut_ok=HAUT_ALT)
    if rang not in NACKT and neue_regeln(rang):       # torso and armour of the pose get the torso colour of the draft, never skin (only arms and legs: ROM_HAUT)
        sp2 = spender.a.copy()
        sp2[np.isin(sp2, HAUT_ALT + LILA + tuple(range(73, 81)))] = trans_index()
        ohne = B.uebertragen(form, Bild(sp2, spender.nx, spender.ny), zeilengewicht=ZEILENGEWICHT)
        arm = ~np.isin(form.a, ROM_HAUT) & form.maske() & np.isin(farbig.a, HAUT_ALT)
        fm = np.pad(form.maske(), 1)
        nachbarn = sum(np.roll(np.roll(fm, dy, 0), dx, 1) for dy in (-1, 0, 1) for dx in (-1, 0, 1) if dy or dx)[1:-1, 1:-1]
        farbig.a[arm] = ohne.a[arm]
        farbig.a[arm & (nachbarn <= 2)] = KLINGE_STAHL      # thin lines are blades: steel, never skin and never torso colour
    box = None
    if rang in NACKT and sm.any():          # shield of the pose: its frame defines the position of the round shield
        ys, xs = np.where(sm)
        box = (int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max()))
        farbig.a[sm] = SCHILD_PLATZ
        # shield rim and the hand that held the Roman shield (skin within the shield rectangle): no body, no placeholder.
        # The round shield sits in front of the body; the forearm beside it would form a detached skin block.
        farbig.a[rom_schild(rang, form.a, form.maske()) & np.isin(form.a, SCHILD_RAND_ROM + HAUT_ROM_SCHILD)] = trans_index()
        farbig.a[(roemer_soll(rang, form0).a == trans_index()) & form0.maske()] = trans_index()      # detached hand of the shield
    if neue_regeln(rang):
        farbig.soll = roemer_soll(rang, form0)
    return farbig, box


def luecke(rang: int, seite: int, rid: int, wahl: tuple | None = None) -> tuple:
    """`luecke_vor`, then the same rework as for the drafts (walking set head, torso, cloak). Returns (image, info)."""
    farbig, box = luecke_vor(rang, seite, rid)
    return kopf_tauschen(farbig, rang, seite, box, wahl=wahl, umhang="neu")


def treffer(rang: int, seite: int, rid: int, abwehr0: Bild) -> Bild:
    """Hit image: colour of the Roman silhouette (flash), shape of the new defence image of the same side."""
    src = original(ARCHIV, rid)
    farbe = int(np.bincount(src.a[src.maske()]).argmax())
    out = np.full_like(abwehr0.a, trans_index())
    out[abwehr0.maske()] = farbe
    return Bild(out, abwehr0.nx, abwehr0.ny)


def alle(rang: int) -> dict:
    """Target image id -> (image, source, role, info) for the computed fight images of a rank. Source 'alt' = draft
    BabSoldiers_Old (attack), 'rom' = Roman pose with the colours of the draft (defence of the private, hit). The walking
    set head is the same for all images of a side, its offset is smoothed per sequence (`kopf_wahl`). Sequences with
    finished images (`fertig`) are not computed; of those only the hit image is built, from the first defence image. The
    defence of the private is redrawn on the computed body (`abwehr.gefreiter`)."""
    bab, rom = kampf_tabelle("Babylonians")[rang], kampf_tabelle("Romans")[rang]
    res = {}
    for seite in range(2):
        t = bab[seite]
        folgen = []        # per sequence: [(target image id, image, shield frame, source, role)]
        if fertig(t["angriff"]) is None:
            folgen.append([(t["angriff"][i], alt_bild(rang, seite, i), None, "alt", f"angriff s{seite} {i}")
                           for i in range(8)])
        eigen = fertig(t["abwehr"][0])
        if eigen is None:
            vor = {}
            for a in range(3):
                f = []
                for i in range(8):
                    rid = rom[seite]["abwehr"][a][i]
                    if rid not in vor:
                        vor[rid] = luecke_vor(rang, seite, rid)
                    f.append((t["abwehr"][a][i], vor[rid][0], vor[rid][1], "rom", f"abwehr{a} s{seite} {i}"))
                folgen.append(f)
        S = [[kopf_scores(_zone(b, rang)[3], _zone(b, rang)[2], rang, seite) for _, b, _, _, _ in f] for f in folgen]
        wahlen = kopf_wahl(S) if S else []
        for f, w in zip(folgen, wahlen):
            for (zid, b, box, her, rolle), wl in zip(f, w):
                n, info = kopf_tauschen(b, rang, seite, box, wahl=wl, umhang="auto" if her == "alt" else "neu")
                if (rang, seite, her) == (1, 1, "alt"):
                    n = bronze.angriff_west(n)
                res[zid] = (n, her, rolle, info)
        if rang == 0 and seite == 0:
            koerper = [res[i][0] for i in t["abwehr"][abwehr.KOERPER]]
            schildabwehr = [abwehr.gefreiter(koerper, f) for f in abwehr.FOLGEN]
        if rang == 0:
            for ids, bilder in zip(t["abwehr"], schildabwehr):
                for zid, b in zip(ids, bilder):
                    res[zid] = (abwehr.spiegeln(b) if seite else b, *res[zid][1:])
        n0 = lade_bmp(eigen[0]) if eigen else res[t["abwehr"][0][0]][0]
        res[t["treffer"]] = (treffer(rang, seite, rom[seite]["treffer"], n0), "rom", f"treffer s{seite}", {"helm_reste": 0})
    return res
