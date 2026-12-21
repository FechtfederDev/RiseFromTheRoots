"""HD version of a building's open door, derived from the HD base image of the building (used by kern_rfr/sommer.py).

RttR draws a finished building with a closed door (base, index 250 + 5·type) and overlays the open door as a separate
graphic (index 250 + 5·type + 4, catalogue `…/tuer`, `noBuilding::DrawDoor`) while no worker is inside or briefly when
one enters. Besides the opening, the door graphic usually also contains frame and wall in the same colours as the base.

Derivation without GPU, per original pixel of the door graphic:
- unchanged: pixels with the same colour in the open door as in the base (frame, wall) → taken from the HD base;
- changed: everything else (opening, the swung-open leaf for some nations, the raised portcullis)
  → the original (open door over the base) upscaled softly: nearest × factor, then Gaussian. Colour and gradients come
  from the original; edges blend into the HD base through a soft mask.
Alpha is exactly the door graphic nearest × factor; logical size and origin stay those of the original.
"""

import numpy as np

GLEICH_TOLERANZ = 6     # max. deviation per channel (0–255) beyond which an open-door pixel counts as changed
WEICH = 0.5             # Gaussian sigma of the upscaled opening in original pixels
UEBERGANG = 0.3         # Gaussian sigma of the transition mask HD base ↔ opening in original pixels
INSEL_MIN = 6           # smaller areas of unchanged pixels inside the door (not touching the edge) count as changed
HD_ABWEICHUNG = 30      # max. channel deviation block mean of HD base ↔ original at the edge of the opening
RAND = 2                # surrounding original pixels used as context for blurring


def _gauss(a: np.ndarray, sigma: float) -> np.ndarray:
    """Separable Gaussian (numpy, edge-extended) over the first two axes."""
    a = a.astype(np.float64)
    if sigma <= 0:
        return a
    n = int(np.ceil(3 * sigma))
    k = np.exp(-0.5 * (np.arange(-n, n + 1) / sigma) ** 2)
    k /= k.sum()
    for achse in (0, 1):
        pad = [(0, 0)] * a.ndim
        pad[achse] = (n, n)
        p = np.pad(a, pad, mode="edge")
        a = sum(k[i] * np.take(p, np.arange(i, i + a.shape[achse]), axis=achse) for i in range(2 * n + 1))
    return a


def _feld(bild: np.ndarray, x0: int, y0: int, b: int, h: int) -> np.ndarray:
    """Crop [x0, x0+w) × [y0, y0+h) of an RGBA image, transparent outside."""
    out = np.zeros((h, b, 4), bild.dtype)
    H, W = bild.shape[:2]
    xa, ya, xb, yb = max(x0, 0), max(y0, 0), min(x0 + b, W), min(y0 + h, H)
    if xa < xb and ya < yb:
        out[ya - y0:yb - y0, xa - x0:xb - x0] = bild[ya:yb, xa:xb]
    return out


def _nachbarn(m: np.ndarray, r: int = 1) -> np.ndarray:
    """Dilation of a boolean mask with a (2r+1)² square."""
    p = np.pad(m, r)
    h, w = m.shape
    return np.any([p[dy:dy + h, dx:dx + w] for dy in range(2 * r + 1) for dx in range(2 * r + 1)], axis=0)


def _inseln(m: np.ndarray, min_px: int, frei: np.ndarray) -> np.ndarray:
    """Connected components (4-neighbourhood) of m with fewer than min_px pixels that do not touch frei."""
    klein = np.zeros_like(m)
    gesehen = np.zeros_like(m)
    for y0, x0 in zip(*np.nonzero(m)):
        if gesehen[y0, x0]:
            continue
        stapel, flaeche = [(y0, x0)], []
        gesehen[y0, x0] = True
        while stapel:
            y, x = stapel.pop()
            flaeche.append((y, x))
            for yy, xx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
                if 0 <= yy < m.shape[0] and 0 <= xx < m.shape[1] and m[yy, xx] and not gesehen[yy, xx]:
                    gesehen[yy, xx] = True
                    stapel.append((yy, xx))
        if len(flaeche) < min_px and not any(frei[p] for p in flaeche):
            klein[tuple(np.array(flaeche).T)] = True
    return klein


def _farbfit(quelle: np.ndarray, ziel: np.ndarray, sel: np.ndarray) -> np.ndarray:
    """Fit quelle to ziel with an affine map per channel (least squares on sel), slope limited to 0.5–2."""
    out = quelle.copy()
    if sel.sum() < 16:
        return out
    for c in range(3):
        x, y = quelle[..., c][sel], ziel[..., c][sel]
        vx = x.var()
        m = float(np.clip(((x - x.mean()) * (y - y.mean())).mean() / vx, 0.5, 2.0)) if vx > 1e-6 else 1.0
        out[..., c] = (quelle[..., c] - x.mean()) * m + y.mean()
    return out


VERFAHREN = ("weich", "scharf")   # default weich; scharf: opening with its own edge
SCHARF_SIGMA = 0.35     # Gaussian sigma of the opening mask in original pixels (rounds the steps of the pixel edge)
SCHARF_STEIL = 3.0      # edge steepness around 0.5 (1 = linear ramp, larger = sharper)
SCHARF_FARBE = 0.6      # Gaussian sigma of the opening colour in original pixels, weighted by the opening mask


def ableiten(basis: np.ndarray, tuer: np.ndarray, hd: np.ndarray, x0: int, y0: int, f: int,
             spender: np.ndarray | None = None, verfahren: str = "weich") -> tuple[np.ndarray, dict]:
    """basis: original base RGBA (h, w, 4); tuer: open door RGBA (th, tw, 4); hd: HD base RGBA (h·f, w·f, 4);
    (x0, y0): position of the door graphic in the base (base origin − door origin); spender (optional): HD building with
    open door, same size as hd, provides the changed pixels instead of the soft upscale; verfahren "scharf" (without
    spender): the opening gets its own smoothed edge and takes only the colours of the changed pixels, so the wall of
    the door graphic does not bleed into the opening (no blurry fringe).
    Returns (HD door RGBA (th·f, tw·f, 4), measurements)."""
    if verfahren not in VERFAHREN:
        raise ValueError(f"Türverfahren {verfahren!r} unbekannt (erlaubt: {', '.join(VERFAHREN)})")
    if verfahren == "scharf" and spender is not None:
        raise ValueError("Türverfahren scharf gilt ohne Spender")
    th, tw = tuer.shape[:2]
    if hd.shape[:2] != (basis.shape[0] * f, basis.shape[1] * f):
        raise ValueError(f"HD-Basis {hd.shape[1]}×{hd.shape[0]} ≠ Basis × {f}")
    if spender is not None and spender.shape[:2] != hd.shape[:2]:
        raise ValueError(f"Spender {spender.shape[1]}×{spender.shape[0]} ≠ HD-Basis {hd.shape[1]}×{hd.shape[0]}")
    r = RAND
    o = _feld(basis, x0 - r, y0 - r, tw + 2 * r, th + 2 * r).astype(np.float64)
    t = np.zeros_like(o)
    t[r:r + th, r:r + tw] = tuer
    a = t[..., 3:] / 255
    offen = o[..., :3] * (1 - a) + t[..., :3] * a                     # open door over the base (original)
    offen_a = np.maximum(o[..., 3], t[..., 3])
    sichtbar = t[..., 3] > 0
    gleich = sichtbar & (o[..., 3] > 0) & (np.abs(t[..., :3] - o[..., :3]).max(-1) <= GLEICH_TOLERANZ)
    roh = sichtbar & ~gleich
    # Isolated unchanged pixels between changed ones (gaps between bars, remnants in the gate) belong to the opening:
    # the HD base has its own bars there, not those of the original
    p = np.pad(roh, 1)
    luecke = (p[1:-1, :-2] & p[1:-1, 2:]) | (p[:-2, 1:-1] & p[2:, 1:-1])  # changed left and right, or above and below
    geaendert = sichtbar & (roh | luecke | _inseln(gleich, INSEL_MIN, _nachbarn(~sichtbar)))
    gleich = sichtbar & ~geaendert
    # Unchanged pixels at the edge of the opening where the HD base differs from the original (the model painted the
    # closed door slightly wider) also count as changed; otherwise a strip of the closed door remains
    hd_feld = _feld(hd, (x0 - r) * f, (y0 - r) * f, (tw + 2 * r) * f, (th + 2 * r) * f).astype(np.float64)
    hb = hd_feld.reshape(th + 2 * r, f, tw + 2 * r, f, 4).mean((1, 3))
    abw = np.abs(hb[..., :3] - offen).max(-1)
    passt_nicht = gleich & _nachbarn(geaendert, 1) & (abw > HD_ABWEICHUNG)
    geaendert |= passt_nicht
    gleich &= ~passt_nicht

    def hoch(x):
        return x.repeat(f, 0).repeat(f, 1)  # nearest × f, dtype preserved
    if spender is None and verfahren == "scharf":
        # Opening mask (changed pixels) upscaled smoothly, colour only from the opening (normalized convolution)
        m = hoch(geaendert.astype(np.float64))
        g = np.clip((_gauss(m, SCHARF_SIGMA * f) - 0.5) * SCHARF_STEIL + 0.5, 0, 1)
        sig = SCHARF_FARBE * f
        zaehler = _gauss(hoch(offen * geaendert[..., None]) * m[..., None], sig)
        neu = zaehler / np.maximum(_gauss(m, sig), 1e-6)[..., None]
        w_hd = np.where(hd_feld[..., 3] > 0, 1 - g, 0.0)
        neu = np.where(g[..., None] > 0, neu, hd_feld[..., :3])
    elif spender is None:
        # Blur colours without alpha fringe: weighted by coverage so transparent pixels do not darken the result
        deck = hoch((offen_a > 0).astype(np.float64))
        neu = _gauss(hoch(offen) * deck[..., None], WEICH * f) / np.maximum(_gauss(deck, WEICH * f), 1e-6)[..., None]
    else:
        sp = _feld(spender, (x0 - r) * f, (y0 - r) * f, (tw + 2 * r) * f, (th + 2 * r) * f).astype(np.float64)
        ring = hoch(_nachbarn(sichtbar, r) & ~roh & (o[..., 3] > 0)) & (hd_feld[..., 3] > 0) & (sp[..., 3] > 0)
        neu = _farbfit(sp[..., :3], hd_feld[..., :3], ring)
        neu = np.where(hoch(offen_a > 0)[..., None] & (sp[..., 3:] == 0), hoch(offen), neu)
    # Transition only within unchanged pixels: 0 at the border to the opening, 1 from about 1 HD pixel away. Outside
    # the door graphic the HD base counts as unchanged so the outer edge of the door blends seamlessly into the base
    if verfahren != "scharf" or spender is not None:
        w_hd = np.clip(2 * _gauss(hoch((gleich | ~sichtbar).astype(np.float64)), UEBERGANG * f) - 1, 0, 1) * hoch(gleich)
        w_hd = np.where(hd_feld[..., 3] > 0, w_hd, 0.0)
    rgb = w_hd[..., None] * hd_feld[..., :3] + (1 - w_hd[..., None]) * neu
    s = slice(r * f, (r + th) * f), slice(r * f, (r + tw) * f)
    out = np.zeros((th * f, tw * f, 4), np.uint8)
    out[..., :3] = np.clip(np.round(rgb[s]), 0, 255)
    out[..., 3] = hoch(tuer[..., 3])
    masse = {"pixel": int(sichtbar.sum()), "gleich": int(gleich.sum()), "geaendert": int(geaendert.sum()),
             "hd_weicht_ab": int(passt_nicht.sum()), "verfahren": "spender" if spender is not None else verfahren}
    return out, masse
