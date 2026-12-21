"""Recolouring (numpy and Pillow only), mode "tief". The model deviates slightly from the geometry of the original, so
`tief` matches globally (mean L* with a factor of at most 1.35, mean and spread of a*/b* over the original silhouette)
and adds only a low-frequency residual correction (heavily blurred Lab maps, σ 4 original pixels, strength 0.6,
bounded magnitude); the chroma shift per pixel is at most 30 Lab units."""
import numpy as np
from PIL import Image

ALPHA_MIN = 128
L_GEWICHT = 0.5          # L* counts half when clustering (separates hue and chroma more than light and dark)
KAPPE = 30.0
L_GRENZE = 1.35

_M = np.array([[0.4124564, 0.3575761, 0.1804375], [0.2126729, 0.7151522, 0.0721750],
               [0.0193339, 0.1191920, 0.9503041]])
_M_INV = np.linalg.inv(_M)
_WEISS = _M.sum(1)


def lab(rgb: np.ndarray) -> np.ndarray:
    """sRGB (0–255) → CIE Lab (D65), float64."""
    c = np.asarray(rgb, np.float64)[..., :3] / 255
    c = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    xyz = c @ _M.T / _WEISS
    f = np.where(xyz > (6 / 29) ** 3, np.cbrt(xyz), xyz / (3 * (6 / 29) ** 2) + 4 / 29)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)


def rgb(lab_: np.ndarray) -> np.ndarray:
    """CIE Lab → sRGB uint8 (clipped to the gamut)."""
    fy = (lab_[..., 0] + 16) / 116
    f = np.stack([fy + lab_[..., 1] / 500, fy, fy - lab_[..., 2] / 200], -1)
    xyz = np.where(f > 6 / 29, f ** 3, 3 * (6 / 29) ** 2 * (f - 4 / 29)) * _WEISS
    c = np.clip(xyz @ _M_INV.T, 0, 1)
    c = np.where(c <= 0.0031308, 12.92 * c, 1.055 * c ** (1 / 2.4) - 0.055)
    return np.clip(np.round(c * 255), 0, 255).astype(np.uint8)


def _box(x: np.ndarray, r: int) -> np.ndarray:
    p = np.pad(x, ((r + 1, r), (r + 1, r))).cumsum(0).cumsum(1)
    k = 2 * r + 1
    return p[k:, k:] - p[:-k, k:] - p[k:, :-k] + p[:-k, :-k]


def _gauss(x: np.ndarray, sigma: float) -> np.ndarray:
    """Gaussian approximation (three box filters, sum instead of mean, for normalized convolution)."""
    r = max(1, round((np.sqrt(4 * sigma * sigma + 1) - 1) / 2))
    for _ in range(3):
        x = _box(x, r)
    return x


def _kmeans(x: np.ndarray, gew: np.ndarray, k: int, iter_: int = 25) -> np.ndarray:
    """Weighted k-means, deterministic (start: most frequent colour, then weighted farthest point)."""
    z = [x[np.argmax(gew)]]
    for _ in range(1, k):
        d = np.min([((x - c) ** 2).sum(1) for c in z], 0)
        if d.max() <= 1e-9:
            break
        z.append(x[np.argmax(gew * d)])
    z = np.array(z)
    for _ in range(iter_):
        lab_ = np.argmin(((x[:, None] - z[None]) ** 2).sum(2), 1)
        neu = np.array([np.average(x[lab_ == i], 0, gew[lab_ == i]) if (lab_ == i).any() else z[i]
                        for i in range(len(z))])
        if np.allclose(neu, z):
            break
        z = neu
    return z


def _pixel(img_rgba):
    return lab(img_rgba[..., :3]), img_rgba[..., 3] >= ALPHA_MIN


def _kappen(delta_ab):
    n = np.maximum(np.hypot(delta_ab[..., 0], delta_ab[..., 1]), 1e-6)
    return delta_ab * np.minimum(1.0, KAPPE / n)[..., None]


def _anwenden(qa, lab_q, delta):
    """Apply a Lab shift to the model image where alpha > 0; alpha is unchanged."""
    neu = lab_q + delta
    neu[..., 0] = np.clip(neu[..., 0], 0, 100)
    out = qa.copy()
    sel = qa[..., 3] > 0
    out[..., :3][sel] = rgb(neu[sel])
    return out


def global_(o, qa, staerke=1.0):
    lo, ao = _pixel(o)
    lq, aq = _pixel(qa)
    po, pq = lo[ao], lq[aq]
    g = float(np.clip(po[:, 0].mean() / max(pq[:, 0].mean(), 1e-3), 1 / L_GRENZE, L_GRENZE))
    d = np.zeros_like(lq)
    d[..., 0] = lq[..., 0] * (g - 1)
    for c in (1, 2):
        s = float(np.clip(po[:, c].std() / max(pq[:, c].std(), 1e-3), 0.6, 1.5))
        neu = po[:, c].mean() + (lq[..., c] - pq[:, c].mean()) * s
        d[..., c] = neu - lq[..., c]
    d[..., 1:] = _kappen(d[..., 1:] * staerke)
    d[..., 0] *= staerke
    return _anwenden(qa, lq, d), {"l_faktor": round(g, 3)}


def _weich(x, m, sigma):
    n = np.maximum(_gauss(m, sigma), 1e-3)
    return _gauss(x * m, sigma) / n


def tief(o, qa, sigma_o=4.0, staerke=0.6, grenze=15.0):
    """o: original (RGBA, uint8), qa: model image (RGBA, uint8, original × factor) → (RGBA, parameters)."""
    g, info = global_(o, qa)
    f = qa.shape[1] // o.shape[1]
    lo, ao = _pixel(o)
    lg, ag = _pixel(g)
    mo = ao.astype(np.float64)
    h, w = o.shape[:2]
    mg = ag.astype(np.float64)

    def runter(x):
        return x.reshape(h, f, w, f, *x.shape[2:]).mean((1, 3))
    mg_o = runter(mg)
    lg_o = runter(lg * mg[..., None]) / np.maximum(mg_o[..., None], 1e-3)
    m = np.minimum(mo, (mg_o > 0.5).astype(np.float64))
    diff = np.stack([_weich(lo[..., c], m, sigma_o) - _weich(lg_o[..., c], m, sigma_o) for c in range(3)], -1)
    diff[..., 0] = np.clip(diff[..., 0], -8, 8)
    n = np.maximum(np.hypot(diff[..., 1], diff[..., 2]), 1e-6)
    diff[..., 1:] *= np.minimum(1.0, grenze / n)[..., None]
    gross = np.stack([np.asarray(Image.fromarray(diff[..., c].astype(np.float32), "F").resize(
        (qa.shape[1], qa.shape[0]), Image.BILINEAR), np.float64) for c in range(3)], -1)
    return _anwenden(g, lg, gross * staerke), info
