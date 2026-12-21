"""Post-processing: magenta chroma keying (numpy and Pillow only).

FLUX.2 klein renders on magenta (255,0,255). Background is anything magenta-like, including darkened tones: with
m = min(R,B) − G, alpha blends softly between KEY_M0 (fully building) and KEY_M1 (fully background), limited to the
original silhouette dilated by GRENZE original pixels. Magenta fringes are desaturated; magenta parts of the original
inside the silhouette (`key_schutz`) stay opaque.
`key_bild` only resizes and keys; `bearbeiten` is the full chain: structural alignment (ausrichtung.py), keying and
deep recolouring (farbe.py)."""
import numpy as np
from PIL import Image, ImageFilter

from . import ausrichtung, farbe

KEY_M0, KEY_M1 = 25.0, 70.0
KEY_SCHUTZ_ROH = 110.0
GRENZE = 1.0
KANTE_AA = 0.6


def _box(x: np.ndarray, r: int) -> np.ndarray:
    """Sum over a (2r+1)² window (zero-padded edges), via integral image."""
    p = np.pad(x, ((r + 1, r), (r + 1, r))).cumsum(0).cumsum(1)
    k = 2 * r + 1
    return p[k:, k:] - p[:-k, k:] - p[k:, :-k] + p[:-k, :-k]


def gauss_naeherung(x: np.ndarray, sigma: float) -> np.ndarray:
    """Gaussian approximation (three box filters, sum instead of mean, for normalized convolution)."""
    r = max(1, round((np.sqrt(4 * sigma * sigma + 1) - 1) / 2))
    for _ in range(3):
        x = _box(x, r)
    return x


def _weiten(m, px):
    k = 2 * int(round(px)) + 1
    return np.asarray(Image.fromarray(m.astype(np.uint8) * 255).filter(ImageFilter.MaxFilter(k))) > 0 if k > 1 else m


def gauss_fein(x, sigma):
    """Exact separable Gaussian for small sigmas (edge smoothing), edge-extended."""
    if sigma <= 0:
        return x
    r = max(1, int(np.ceil(3 * sigma)))
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2)
    k /= k.sum()
    p = np.pad(x, r, mode="edge")
    y = sum(k[i] * p[:, i:i + x.shape[1]] for i in range(2 * r + 1))
    return sum(k[i] * y[i:i + x.shape[0]] for i in range(2 * r + 1))


def key_schutz(o_img, rgb, f):
    """Magenta parts of the original are not key background → boolean mask on the target grid."""
    o = np.asarray(o_img.convert("RGBA"), np.float64)
    deckend = o[..., 3] >= 250
    m_o = np.minimum(o[..., 0], o[..., 2]) - o[..., 1]
    pad = np.pad(deckend, 1, constant_values=False)
    innen = np.ones_like(deckend)
    for dy in range(3):
        for dx in range(3):
            innen &= pad[dy:dy + deckend.shape[0], dx:dx + deckend.shape[1]]
    ziel = rgb.shape[1::-1]
    hoch = lambda b: np.asarray(Image.fromarray(b.astype(np.uint8) * 255).resize(ziel, Image.NEAREST)) > 0  # noqa: E731
    kern = hoch(deckend & (m_o > KEY_M0) & innen)
    if not kern.any():
        return kern
    m = np.minimum(rgb[..., 0], rgb[..., 2]) - rgb[..., 1]
    return _weiten(kern, max(1, f // 2)) & hoch(innen) & (m < KEY_SCHUTZ_ROH)


def freistellen_key(o_in, rgb, gueltig, f, o_img=None):
    """Magenta chroma key → (alpha 0..1, desaturated rgb, parameters). o_in: original silhouette (bool) on the target grid."""
    m = np.minimum(rgb[..., 0], rgb[..., 2]) - rgb[..., 1]
    alpha = np.clip((KEY_M1 - m) / (KEY_M1 - KEY_M0), 0, 1)
    sig = 0.5 * GRENZE * f
    grenze = gauss_naeherung(o_in.astype(np.float64), sig) / np.maximum(gauss_naeherung(np.ones(o_in.shape), sig), 1e-6) >= 0.023
    schutz = key_schutz(o_img, rgb, f) if o_img is not None else np.zeros(m.shape, bool)
    alpha = np.where(schutz, 1.0, alpha)
    alpha = np.where(grenze & gueltig, alpha, 0.0)
    ueber = np.where(schutz, 0.0, np.maximum(m, 0))[..., None]
    farbe = rgb.copy()
    farbe[..., [0, 2]] = np.clip(rgb[..., [0, 2]] - ueber, 0, 255)
    alpha = gauss_fein(alpha, KANTE_AA)
    return alpha, farbe, {"fehlt_anteil": round(float(((alpha < 0.5) & o_in).sum() / max(o_in.sum(), 1)), 4)}


def key_bild(original: Image.Image, roh: Image.Image) -> tuple[Image.Image, dict]:
    """Raw image on magenta + original (RGBA) → (keyed RGBA image at original × factor, parameters)."""
    f = max(1, round(roh.width / original.width))
    ziel = (original.width * f, original.height * f)
    if roh.size != ziel:
        roh = roh.resize(ziel, Image.LANCZOS)
    rgb = np.asarray(roh.convert("RGB"), np.float64)
    o_a = np.asarray(original.getchannel("A").resize(ziel, Image.LANCZOS), np.float64) / 255
    gueltig = np.ones(rgb.shape[:2], bool)
    alpha, farbe, info = freistellen_key(o_a >= 0.5, rgb, gueltig, f, original)
    qa = np.dstack([np.clip(farbe, 0, 255), np.clip(alpha, 0, 1) * 255]).round().astype(np.uint8)
    return Image.fromarray(qa, "RGBA"), {"faktor": f, "freistellen": "key", **info}


def bearbeiten(original: Image.Image, roh: Image.Image, nachfaerben: bool = True) -> tuple[Image.Image, dict]:
    """Full post-processing chain: raw image (magenta background) → structural alignment to original × factor →
    keying → deep recolouring → RGBA image."""
    f = max(1, round(roh.width / original.width))
    original = original.convert("RGBA")
    q, ausr = ausrichtung.ausrichten(original, roh.convert("RGBA"), f)
    rgb = np.asarray(q.convert("RGB"), np.float64)
    gueltig = np.asarray(q.getchannel("A")) >= 128
    o_a = np.asarray(original.getchannel("A").resize(rgb.shape[1::-1], Image.LANCZOS), np.float64) / 255
    alpha, farbe_, info = freistellen_key(o_a >= 0.5, rgb, gueltig, f, original)
    qa = np.dstack([np.clip(farbe_, 0, 255), np.clip(alpha, 0, 1) * 255]).round().astype(np.uint8)
    info = {"faktor": f, "ausrichtung": ausr, "freistellen": "key", **info}
    if nachfaerben:
        qa, fi = farbe.tief(np.array(original), qa)
        info |= {"farbe": "tief", **fi}
    return Image.fromarray(qa, "RGBA"), info


def chroma_reste(bild: Image.Image) -> float:
    """Share of opaque pixels (alpha >= 128) with magenta residue (m above KEY_M0): indicates a failed key."""
    a = np.asarray(bild.convert("RGBA"), np.float64)
    deckend = a[..., 3] >= 128
    m = np.minimum(a[..., 0], a[..., 2]) - a[..., 1]
    return float(((m > KEY_M0) & deckend).sum() / max(deckend.sum(), 1))
