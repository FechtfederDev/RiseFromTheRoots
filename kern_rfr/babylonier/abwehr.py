"""Defence of the private (rank 0): he steps back and holds his round shield in front of face and chest.

The private has no weapon, only the shield. His body comes from the images `kampf.py` computes from the Roman poses on
the player's machine, the full round shield and its position are defined here. The defence images of the other ranks are
finished drawings (`quelle/fertig/`).
"""
import numpy as np

from .grund import Bild, trans_index

# Round shield of the private in his attack draft (palette of the walking set)
RUNDSCHILD = """
. . 58 60 60 58 . .
. 59 61 62 62 61 59 .
58 61 200 196 196 200 61 58
60 62 196 195 195 196 62 60
61 196 195 201 214 195 196 61
60 62 196 195 195 196 62 60
58 61 200 196 196 200 61 58
. 59 61 62 62 61 59 .
. . 58 60 60 58 . .
"""
SCHILD_LINKS, SCHILD_OBEN = -4, -4      # position of the first shield pixel relative to the shield centre
BUCKEL = 201                            # boss of the shield, marks its centre in the computed images
SCHULTER = (-10, -10)
ARM = (172, 28)                         # light and dark skin tone of the raised arm
KOERPER = 1                             # defence sequence of the Roman poses that supplies the body (0-2)
# The three defence sequences (the game picks one at random). Per image: step back (pixels) and shield centre; None =
# shield as in the computed image. 1: shield in front of face and chest, 2: earlier with a short step, 3: later, a long
# step and a higher shield.
FOLGEN = [
    [(0, None), (0, None), (-1, (-5, -10)), (-2, (-5, -11)), (-3, (-5, -11)), (-3, (-5, -11)), (-3, (-5, -11)), (-3, (-5, -11))],
    [(0, None), (0, (-5, -9)), (-1, (-4, -10)), (-2, (-4, -10)), (-3, (-4, -11)), (-3, (-5, -11)), (-3, (-5, -12)), (-3, (-5, -12))],
    [(0, None), (-1, None), (-2, (-6, -9)), (-4, (-5, -11)), (-4, (-5, -12)), (-5, (-4, -12)), (-5, (-4, -12)), (-4, (-5, -11))],
]


def _linie(p, q) -> list:
    """Bresenham line without L-shaped corners."""
    (x0, y0), (x1, y1) = p, q
    dx, dy = abs(x1 - x0), -abs(y1 - y0)
    sx, sy = (1 if x0 < x1 else -1), (1 if y0 < y1 else -1)
    err, pts = dx + dy, [(x0, y0)]
    while (x0, y0) != (x1, y1):
        e2 = 2 * err
        if e2 >= dy:
            err, x0 = err + dy, x0 + sx
        if e2 <= dx:
            err, y0 = err + dx, y0 + sy
        pts.append((x0, y0))
    out = []
    for i, pt in enumerate(pts):
        if out and i < len(pts) - 1 and all(abs(out[-1][k] - pts[i + 1][k]) == 1 for k in (0, 1)):
            continue
        out.append(pt)
    return out


def _punkte(b: Bild) -> dict:
    return {(int(x) - b.nx, int(y) - b.ny): int(b.a[y, x]) for y, x in np.argwhere(b.maske())}


def _bild(p: dict) -> Bild:
    xs, ys = [x for x, _ in p], [y for _, y in p]
    x0, y0 = min(xs) - 1, min(ys) - 1
    a = np.full((max(ys) - y0 + 2, max(xs) - x0 + 2), trans_index(), np.uint8)
    for (x, y), v in p.items():
        a[y - y0, x - x0] = v
    return Bild(a, -x0, -y0)


def spiegeln(b: Bild) -> Bild:
    """Other side: mirrored at the fight point as the images in ROM_BOBS."""
    return Bild(b.a[:, ::-1], b.w - b.nx, b.ny)


def gefreiter(koerper: list, folge: list) -> list:
    """The 8 defence images of one of FOLGEN facing east from the first three computed images of the sequence KOERPER."""
    ruhe = [_punkte(b) for b in koerper[:3]]
    zeilen = [z.split() for z in RUNDSCHILD.strip().splitlines()]
    schild = {(SCHILD_LINKS + i, SCHILD_OBEN + j): int(v) for j, z in enumerate(zeilen) for i, v in enumerate(z) if v != "."}
    out = []
    for i, (dx, mitte) in enumerate(folge):
        p = dict(ruhe[min(i, 2)])
        if mitte:                        # take the narrow shield of the computed image away
            cx, cy = next(q for q, v in p.items() if v == BUCKEL and q[1] < -2)
            p = {(x, y): v for (x, y), v in p.items() if not (cx - 2 <= x and cy - 4 <= y <= cy + 6 and y < 0)}
            for x, y in _linie(SCHULTER, (mitte[0], mitte[1] + 2)):
                p[(x, y)] = ARM[0]
                p[(x, y + 1)] = ARM[1]
            p |= {(x + mitte[0], y + mitte[1]): v for (x, y), v in schild.items()}
        out.append(_bild({(x + dx, y): v for (x, y), v in p.items()}))
    return out
