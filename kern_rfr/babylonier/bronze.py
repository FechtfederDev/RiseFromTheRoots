"""Bronze sword of the private first class and the sergeant (ranks 1 and 2) in every image.

Spikeone's attack drafts give both a bronze sword; his walking set gives them a steel one and the west side of the
private first class has grey and brown blade colours. Only blade pixels change colour here, no shape changes. This is a
step of its own after the drawings are loaded; the drawings themselves are shipped unmodified.
"""
import numpy as np

from .grund import Bild

LAUFSET = range(907, 907 + 2 * 48)      # walking set images of ranks 1 and 2 (per rank 8 steps x 6 directions)
KLINGE, SPITZE = 80, 193                # blade and point in the walking set, used for nothing else in these ranks
SPITZE_NEU, HAND_NEU, GRIFF_NEU = 18, 19, 20      # half at the point, half at the hand, hilt
HAUT = (171, 172, 173)
# west side of the private first class: colours of point, blade and hilt in the draft
ANGRIFF = {204: SPITZE_NEU, 27: HAND_NEU, 103: GRIFF_NEU}


def _weit(p, q) -> int:
    return max(abs(p[0] - q[0]), abs(p[1] - q[1]))


def laufbild(b: Bild) -> Bild:
    """Walking image with a bronze blade; unchanged if no blade is visible."""
    a = b.a.copy()
    klinge = [(int(y), int(x)) for y, x in np.argwhere((a == KLINGE) | (a == SPITZE))]
    if not klinge:
        return b
    _, e1, e2 = max((_weit(p, q), p, q) for p in klinge for q in klinge)
    weiss = [p for p in klinge if a[p] == SPITZE]
    if weiss:
        am_ende = min(_weit(e1, q) for q in weiss) <= min(_weit(e2, q) for q in weiss)
    else:                                # no white point: the end with less skin around it
        def haut(p):
            return int(np.isin(a[max(p[0] - 1, 0):p[0] + 2, max(p[1] - 1, 0):p[1] + 2], HAUT).sum())
        am_ende = haut(e1) < haut(e2)
    spitze, griff = (e1, e2) if am_ende else (e2, e1)
    for p in klinge:
        a[p] = SPITZE_NEU if _weit(p, spitze) < _weit(p, griff) else HAND_NEU
    return Bild(a, b.nx, b.ny)


def angriff_west(b: Bild) -> Bild:
    """Attack image of the private first class facing west with the bronze tones of the east side. The blade is the
    region of the draft's blade colours connected to the westernmost pixel at blade height."""
    a = b.a.copy()
    h, w = a.shape
    unten = b.ny - 5                     # the ground shadow uses the same grey
    start = min(((int(x), int(y)) for y, x in np.argwhere(a[:unten] == 204)), default=None)
    if start is None:
        return b
    offen, klinge = [start], set()
    while offen:
        x, y = offen.pop()
        if (x, y) in klinge or not (0 <= x < w and 0 <= y < unten) or int(a[y, x]) not in ANGRIFF:
            continue
        klinge.add((x, y))
        offen += [(x + dx, y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)]
    for x, y in klinge:
        a[y, x] = ANGRIFF[int(b.a[y, x])]
    if not any(int(b.a[y, x]) == 27 for x, y in klinge):      # only the point is visible: its inner pixel is darker
        x, y = max(klinge)
        a[y, x] = HAND_NEU
    return Bild(a, b.nx, b.ny)
