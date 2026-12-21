"""Alignment of the model image to the original (numpy and Pillow only).

Estimates per-axis scale and offset by structural comparison (gradient correlation of luma), using a coordinate search
at three step sizes."""
import numpy as np
from PIL import Image

BODEN = np.array([110, 150, 70], np.float64)   # background the original is composited on for the structural comparison
GLATT = 1        # pre-smoothing radius in input pixels (ignores the dithering of the pixel art)
FENSTER = 3      # radius of the correlation window (7×7)
EPS = 1e-9


def luma(a: np.ndarray) -> np.ndarray:
    return a[..., 0] * 0.299 + a[..., 1] * 0.587 + a[..., 2] * 0.114


def _box_mittel(x: np.ndarray, r: int) -> np.ndarray:
    """Mean over a (2r+1)² window via integral image (edge-extended)."""
    p = np.pad(x, r + 1, mode="edge").cumsum(0).cumsum(1)
    k = 2 * r + 1
    s = p[k:, k:] - p[:-k, k:] - p[k:, :-k] + p[:-k, :-k]
    return s[: x.shape[0], : x.shape[1]] / (k * k)


def _gradienten(y: np.ndarray, glatt: int = GLATT):
    y = _box_mittel(y.astype(np.float64), glatt) if glatt else y.astype(np.float64)
    p = np.pad(y, 1, mode="edge")
    return (p[1:-1, 2:] - p[1:-1, :-2]) * 0.5, (p[2:, 1:-1] - p[:-2, 1:-1]) * 0.5


def struktur_karten(ref_luma: np.ndarray, aus_luma: np.ndarray, r: int = FENSTER, glatt: int = GLATT):
    """(value, weight) per pixel: weight = gradient energy of the original, value = weight · local correlation."""
    ax, ay = _gradienten(ref_luma, glatt)
    bx, by = _gradienten(aus_luma, glatt)
    ea = np.maximum(_box_mittel(ax * ax + ay * ay, r), 0)
    eb = np.maximum(_box_mittel(bx * bx + by * by, r), 0)
    cab = _box_mittel(ax * bx + ay * by, r)
    rho = np.clip(cab / (np.sqrt(ea * eb) + EPS), -1, 1)
    return ea * rho, ea


def struktur_verhaeltnis(wert: np.ndarray, gewicht: np.ndarray) -> float:
    w = gewicht.sum()
    return float(wert.sum() / w) if w > 1e-9 else 1.0


def _struktur(o_luma, bild, w, h):
    k = np.asarray(bild.resize((w, h), Image.BOX), np.float64)
    a = k[..., 3:4] / 255
    rgb = k[..., :3] * a + BODEN * (1 - a)
    return struktur_verhaeltnis(*struktur_karten(o_luma, luma((rgb / 255).astype(np.float32)).astype(np.float64)))


def ausrichten(o_img: Image.Image, q: Image.Image, f: int):
    """Place model image q (RGBA) onto original × f. Returns (RGBA image, parameters). Alpha is 0 outside the model image."""
    W, H = o_img.width * f, o_img.height * f
    o = np.asarray(o_img, np.float64)
    a = o[..., 3:4] / 255
    o_luma = luma(((o[..., :3] * a + BODEN * (1 - a)) / 255).astype(np.float32)).astype(np.float64)
    sx0, sy0 = q.width / W, q.height / H

    def warp(p):
        kx, ky, dx, dy = p
        ax, ay = sx0 * kx, sy0 * ky
        koeff = (ax, 0, q.width / 2 - ax * W / 2 - dx * f * sx0, 0, ay, q.height / 2 - ay * H / 2 - dy * f * sy0)
        return q.transform((W, H), Image.AFFINE, koeff, Image.BICUBIC)

    p = [1.0, 1.0, 0.0, 0.0]
    best = start = _struktur(o_luma, warp(p), o_img.width, o_img.height)
    for schritt in ((0.01, 0.5), (0.004, 0.2), (0.002, 0.1)):
        besser = True
        while besser:
            besser = False
            for i, d in ((0, schritt[0]), (1, schritt[0]), (2, schritt[1]), (3, schritt[1])):
                for sgn in (1, -1):
                    t = list(p)
                    t[i] += sgn * d
                    if abs(t[0] - 1) > 0.05 or abs(t[1] - 1) > 0.05 or abs(t[2]) > 3 or abs(t[3]) > 3:
                        continue
                    v = _struktur(o_luma, warp(t), o_img.width, o_img.height)
                    if v > best + 1e-4:
                        best, p, besser = v, t, True
    return warp(p), {"kx": round(p[0], 4), "ky": round(p[1], 4), "dx": round(p[2], 2), "dy": round(p[3], 2),
                     "struktur_vorher": round(start, 3), "struktur": round(best, 3)}
