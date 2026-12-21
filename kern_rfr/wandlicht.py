"""Wall light: lit and shaded sides of sprites as a map whose intensity is adjustable at runtime.

Game-independent, numpy only. One map `w` per sprite (resolution of the HD graphic) stores the painted self-shading
as a light value in stops: w = log2(shading / median shading of the sprite), clamped to ±W_BEREICH. w > 0 is the sunny
side, w < 0 the shaded side, 0 neutral. It is applied multiplicatively with a parameter k:

    rgb' = rgb · 2^(k · w)        (k > 0: sunny side brighter, shaded side darker; k < 0: flatter, k = −1 removes
                                    the detected shading completely; k = 0: bit-identical)

This costs one texture fetch and one exp2 per pixel in the sprite shader.

Methods for computing the map:
  rampen     (a) From the original sprite: the graphic is palette-based and every colour belongs to a brightness ramp
             of the palette (material). Shading = linear luminance relative to the bright end of the same ramp in the
             sprite (percentile), robustly smoothed (windowed median), then scaled to HD size either bilinearly or
             guided (joint bilateral upsampling with the HD luma as guide, keeping surface edges sharp).
  normalen   (b) N·L from a normal map (normal estimator or depth from a freely licensed model).
  silhouette (c) Geometric heuristic: wall side from the slope of the lower silhouette per column (isometric: falling
             to the right = left wall, rising = right wall) plus curvature from the blurred alpha.
`synth_haus` builds a test house with known normals, palette and HD version as ground truth for benchmarks and tests.
"""

from __future__ import annotations

import numpy as np

W_BEREICH = 1.0          # map in stops, ±1 = factor 0.5 … 2
AMBIENT = 0.35           # share of ambient light in the N·L shading of methods b and c
# View: x right, y up, z towards the viewer. Light from front left above (shadows fall to the back right).
# World: X to the lower right, Y to the lower left, Z up. Derived from the shadow shear of the original (+0.55 h,
# −0.45 h): shadow per unit height (−0.135, −0.77) on the ground, hence sun at (0.135, 0.77, 1), elevation 52°.
LICHT_WELT = (0.135, 0.77, 1.0)
RAMPE_PERZENTIL = 90     # bright end of a ramp in the sprite = fully lit
RAMPE_MIN_PIXEL = 6      # smaller materials carry no shading (sample too small)
RAMPE_MIN_ANTEIL = 0.06  # materials below 6 % of the sprite area (door, window, chimney, barrel) take the light
                         # of their surroundings: they usually sit on a surface, their own brightness says nothing
MEDIAN_FENSTER = 5       # robust smoothing in original pixels
JBU_SIGMA_RAUM = 1.0     # joint bilateral upsampling: spatial sigma in original pixels
JBU_SIGMA_LUMA = 0.35    # … and in log2 luma of the HD graphic
ALPHA_MIN = 0.5


# ---------------------------------------------------------------- Basics
def linear(rgb8: np.ndarray) -> np.ndarray:
    c = np.asarray(rgb8, np.float32) / 255.0
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def srgb8(lin: np.ndarray) -> np.ndarray:
    c = np.clip(lin, 0, 1)
    s = np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)
    return np.clip(np.round(s * 255), 0, 255).astype(np.uint8)


def luminanz(rgb8: np.ndarray) -> np.ndarray:
    lin = linear(rgb8)
    return lin[..., 0] * 0.2126 + lin[..., 1] * 0.7152 + lin[..., 2] * 0.0722


def _norm(v) -> np.ndarray:
    v = np.asarray(v, np.float64)
    return v / np.linalg.norm(v)


# view basis of an isometric projection (screen x = X − Y, up = Z against (X + Y))
_R = _norm((1, -1, 0))                       # screen right
_C = _norm((1, 1, 1))                        # towards the viewer (isometric, screen x = X − Y)
_U = np.cross(_R, _C)                        # screen up (positive Z component)


def welt_zu_sicht(v) -> np.ndarray:
    v = np.asarray(v, np.float64)
    return np.array([v @ _R, v @ _U, v @ _C])


def licht_sicht(licht_welt=LICHT_WELT) -> np.ndarray:
    return _norm(welt_zu_sicht(_norm(licht_welt)))


def licht_aus_winkel(azimut_grad: float, hoehe_grad: float) -> np.ndarray:
    """Light direction in view coordinates: azimuth in the image plane (0 = from the right, 90 = from above,
    180 = from the left), elevation = angle to the image plane towards the viewer."""
    a, h = np.radians(azimut_grad), np.radians(hoehe_grad)
    return np.array([np.cos(a) * np.cos(h), np.sin(a) * np.cos(h), np.sin(h)])


def _box(x: np.ndarray, r: int) -> np.ndarray:
    if r <= 0:
        return x
    k = 2 * r + 1
    p = np.pad(x, ((r, r), (r, r)), mode="edge").astype(np.float64)
    c = np.cumsum(np.cumsum(np.pad(p, ((1, 0), (1, 0))), 0), 1)
    return ((c[k:, k:] - c[:-k, k:] - c[k:, :-k] + c[:-k, :-k]) / (k * k)).astype(np.float32)


def _gauss(x: np.ndarray, sigma: float) -> np.ndarray:
    """Approximate Gaussian via three box filters."""
    if sigma <= 0:
        return x.astype(np.float32)
    r = max(1, int(round(np.sqrt(12 * sigma * sigma / 3 + 1) - 1) // 2))
    y = x.astype(np.float32)
    for _ in range(3):
        y = _box(y, r)
    return y


def _norm_gauss(w: np.ndarray, m: np.ndarray, sigma: float) -> np.ndarray:
    """Normalised convolution: only pixels with m > 0 contribute (no fringe at silhouettes)."""
    z = _gauss(w * m, sigma)
    n = _gauss(m.astype(np.float32), sigma)
    return np.where(n > 1e-4, z / np.maximum(n, 1e-4), 0.0).astype(np.float32)


def normieren(log2s: np.ndarray, alpha: np.ndarray, bereich: float = W_BEREICH) -> np.ndarray:
    """Light value relative to the sprite's median, clamped to ±bereich; 0 outside the silhouette."""
    m = alpha >= ALPHA_MIN
    if not m.any():
        return np.zeros_like(log2s, np.float32)
    w = log2s - float(np.median(log2s[m]))
    return np.where(m, np.clip(w, -bereich, bereich), 0.0).astype(np.float32)


# ---------------------------------------------------------------- Map format in the HD package
NEUTRAL = 128            # byte for w = 0


def kodieren(w: np.ndarray, bereich: float = W_BEREICH) -> np.ndarray:
    """Encode to 8 bits: v = 128 + 127 · w / W, rounded, only 1..255 (0 never occurs, so ±W is symmetric)."""
    return np.clip(np.round(NEUTRAL + 127.0 * np.asarray(w, np.float64) / bereich), 1, 255).astype(np.uint8)


def dekodieren(b: np.ndarray, bereich: float = W_BEREICH) -> np.ndarray:
    """Decode: w = (v − 128) / 127 · W, clamped to ±W (v = 0 yields −W like v = 1)."""
    return np.clip((np.asarray(b, np.float32) - NEUTRAL) / 127.0 * bereich, -bereich, bereich).astype(np.float32)


def halbe_groesse(breite: int, hoehe: int) -> tuple[int, int]:
    """Map size for an HD image: half resolution, rounded up."""
    return (breite + 1) // 2, (hoehe + 1) // 2


def halbieren(w: np.ndarray, alpha: np.ndarray) -> np.ndarray:
    """Map at half resolution (rounded up): texel (i, j) = mean over the pixels of the 2×2 block
    [2i, 2i+1] × [2j, 2j+1] inside the silhouette (alpha ≥ ALPHA_MIN); 0 (neutral) without such pixels.
    This keeps the semi-transparent edge from pulling the map towards the centre."""
    h, b = w.shape
    H, B = (h + 1) // 2 * 2, (b + 1) // 2 * 2
    m = np.zeros((H, B), np.float32)
    z = np.zeros((H, B), np.float32)
    m[:h, :b] = alpha >= ALPHA_MIN
    z[:h, :b] = w * m[:h, :b]
    sm = m.reshape(H // 2, 2, B // 2, 2).sum((1, 3))
    sz = z.reshape(H // 2, 2, B // 2, 2).sum((1, 3))
    return np.where(sm > 0, sz / np.maximum(sm, 1), 0.0).astype(np.float32)


def ausschnitt(w: np.ndarray, x0: int, y0: int, breite: int, hoehe: int) -> np.ndarray:
    """Rectangle [x0, x0+breite) × [y0, y0+hoehe) of w; parts outside w are 0 (neutral). For graphics drawn on top
    of another one that take over its light (open door over the building)."""
    out = np.zeros((hoehe, breite), np.float32)
    h, b = w.shape
    sx0, sy0 = max(x0, 0), max(y0, 0)
    sx1, sy1 = min(x0 + breite, b), min(y0 + hoehe, h)
    if sx1 > sx0 and sy1 > sy0:
        out[sy0 - y0:sy1 - y0, sx0 - x0:sx1 - x0] = w[sy0:sy1, sx0:sx1]
    return out


def anwenden(rgba: np.ndarray, w: np.ndarray, k: float, k_hell: float | None = None,
             schulter: float = 0.0) -> np.ndarray:
    """rgb' = rgb · 2^(k·w) in linear light, alpha unchanged. k = 0 returns the image bit-identical.

    Asymmetric response: k applies to the shaded side (w < 0), `k_hell` (None = k) to the sunny side. `schulter`
    (0..1) dampens only the gain of the sunny side (Reinhard): with m = brightest channel (linear), gain
    Δ = m·(2^e − 1) and headroom H = 1 − m, m' = m + Δ / (1 + schulter·Δ/H). With schulter 1 the light approaches white
    asymptotically instead of clipping; for small Δ/H it stays close to plain 2^e. All channels are scaled by m'/m
    (hue is preserved). The shaded side stays purely multiplicative."""
    kh = k if k_hell is None else k_hell
    if k == 0 and kh == 0:
        return rgba.copy()
    w = np.asarray(w, np.float32)
    e = np.where(w < 0, np.float32(k) * w, np.float32(kh) * w)
    lin = linear(rgba[..., :3])
    g = np.exp2(e).astype(np.float32)
    if schulter > 0:
        m = lin.max(-1)
        d = m * (g - 1)
        h = np.maximum(1 - m, np.float32(1e-6))
        m2 = m + d / (1 + np.float32(schulter) * d / h)
        g = np.where((e > 0) & (m > 0), m2 / np.maximum(m, np.float32(1e-12)), g)
    out = rgba.copy()
    out[..., :3] = srgb8(lin * g[..., None])
    return out


def hangschatten(w: np.ndarray, boden: float, staerke: float, k: float) -> np.ndarray:
    """Light value w (stops) of a sprite standing on ground with light `boden` (stops in linear light, < 0 = shaded
    slope). With g = staerke·min(boden, 0) the sunny side is scaled by max(0, 1 + g) and the whole sprite shifted by
    g / k, so that `anwenden(…, k)` darkens it by g stops. Flat ground, sunny slopes, staerke 0 or k ≤ 0 return w
    unchanged."""
    w = np.asarray(w, np.float32)
    g = float(staerke) * min(float(boden), 0.0)
    if g == 0.0 or k <= 0:
        return w.copy()
    sonne = np.float32(min(max(1.0 + g, 0.0), 1.0))
    return np.where(w > 0, w * sonne, w) + np.float32(g / k)


# ---------------------------------------------------------------- (a) Palette ramps
def rampen(palette: np.ndarray, sprung: float = 75.0) -> np.ndarray:
    """Ramp ID per palette index: consecutive indices with monotonic brightness and small colour steps."""
    p = np.asarray(palette, np.float32).reshape(-1, 3)
    lum = p @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    rid = np.zeros(len(p), np.int32)
    r, richtung = 0, 0
    for i in range(1, len(p)):
        d = float(np.linalg.norm(p[i] - p[i - 1]))
        s = int(np.sign(lum[i] - lum[i - 1]))
        if d > sprung or (richtung and s and s != richtung):
            r, richtung = r + 1, 0
        elif not richtung:
            richtung = s
        rid[i] = r
    return rid


def palettenindex(rgb8: np.ndarray, palette: np.ndarray) -> np.ndarray:
    """Nearest palette index per pixel (exact for original graphics)."""
    p = np.asarray(palette, np.int32).reshape(-1, 3)
    flat = rgb8.reshape(-1, 3).astype(np.int32)
    schluessel = flat[:, 0] * 65536 + flat[:, 1] * 256 + flat[:, 2]
    eind, inv = np.unique(schluessel, return_inverse=True)
    farben = np.stack([eind // 65536, (eind // 256) % 256, eind % 256], 1)
    d = ((farben[:, None, :] - p[None, :, :]) ** 2).sum(-1)
    d[:, 0] += 1 << 30  # index 0 is a transparent/black placeholder; use it only if nothing else matches
    return d.argmin(1)[inv].reshape(rgb8.shape[:2])


def _median_fenster(x: np.ndarray, gueltig: np.ndarray, n: int) -> np.ndarray:
    r = n // 2
    h, b = x.shape
    xp = np.pad(np.where(gueltig, x, np.nan), r, constant_values=np.nan)
    stapel = np.stack([xp[dy:dy + h, dx:dx + b] for dy in range(n) for dx in range(n)], 0)
    with np.errstate(all="ignore"):
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            m = np.nanmedian(stapel, 0)
    return m


def karte_rampen_original(orig_rgba: np.ndarray, palette: np.ndarray, perzentil: float = RAMPE_PERZENTIL,
                          fenster: int = MEDIAN_FENSTER, min_pixel: int = RAMPE_MIN_PIXEL,
                          min_anteil: float = RAMPE_MIN_ANTEIL) -> tuple[np.ndarray, np.ndarray]:
    """Light value log2(L / L_bright(ramp)) at original resolution (not normalised) and the mask of informative
    pixels."""
    a = orig_rgba[..., 3] >= 128
    idx = palettenindex(orig_rgba[..., :3], palette)
    rid = rampen(palette)[idx]
    lum = np.maximum(luminanz(orig_rgba[..., :3]), 1e-4)
    log2s = np.zeros(lum.shape, np.float32)
    traeger = np.zeros(lum.shape, bool)
    # outline pixels (transparent neighbour) are often a dark contour in the original, not shading: excluded
    ap = np.pad(a, 1)
    innen = a & ap[:-2, 1:-1] & ap[2:, 1:-1] & ap[1:-1, :-2] & ap[1:-1, 2:]
    for r in np.unique(rid[a]):
        m = a & (rid == r)
        if m.sum() < max(min_pixel, min_anteil * a.sum()):
            continue
        ref = np.percentile(lum[m], perzentil)
        log2s[m] = np.log2(lum[m] / max(ref, 1e-4))
        traeger |= m & innen
    if fenster > 1 and traeger.any():
        med = _median_fenster(log2s, traeger, fenster)
        log2s = np.where(np.isnan(med), 0.0, med).astype(np.float32)
        traeger = traeger | (a & ~np.isnan(med))
    # fill gaps (small materials) from the surroundings, near to far
    offen = a & ~traeger
    for sigma in (1.5, 4.0, 12.0):
        if not offen.any() or not traeger.any():
            break
        tf = traeger.astype(np.float32)
        z, n = _gauss(log2s * tf, sigma), _gauss(tf, sigma)
        neu = offen & (n > 0.02)
        log2s = np.where(neu, z / np.maximum(n, 1e-4), log2s)
        traeger, offen = traeger | neu, offen & ~neu
    return np.where(a, log2s, 0.0).astype(np.float32), a


def _bilinear_hoch(x: np.ndarray, faktor: int, ziel: tuple[int, int]) -> np.ndarray:
    h, b = x.shape
    H, B = ziel
    ys = (np.arange(H) + 0.5) / faktor - 0.5
    xs = (np.arange(B) + 0.5) / faktor - 0.5
    y0 = np.clip(np.floor(ys).astype(int), 0, h - 1)
    x0 = np.clip(np.floor(xs).astype(int), 0, b - 1)
    y1, x1 = np.clip(y0 + 1, 0, h - 1), np.clip(x0 + 1, 0, b - 1)
    fy = np.clip(ys - y0, 0, 1)[:, None]
    fx = np.clip(xs - x0, 0, 1)[None, :]
    return ((x[y0][:, x0] * (1 - fx) + x[y0][:, x1] * fx) * (1 - fy)
            + (x[y1][:, x0] * (1 - fx) + x[y1][:, x1] * fx) * fy).astype(np.float32)


def hochziehen(w0: np.ndarray, m0: np.ndarray, faktor: int, hd_rgba: np.ndarray, gefuehrt: bool = True,
               sigma_raum: float = JBU_SIGMA_RAUM, sigma_luma: float = JBU_SIGMA_LUMA) -> np.ndarray:
    """Scale a map from original resolution to HD size. Only informative original pixels contribute (no fringe).
    gefuehrt: joint bilateral upsampling (Kopf et al. 2007) with the log2 luma of the HD graphic as guide."""
    H, B = hd_rgba.shape[:2]
    m0f = m0.astype(np.float32)
    if not gefuehrt:
        z = _bilinear_hoch(w0 * m0f, faktor, (H, B))
        n = _bilinear_hoch(m0f, faktor, (H, B))
        return np.where(n > 1e-3, z / np.maximum(n, 1e-3), 0.0).astype(np.float32)
    hl = np.log2(np.maximum(luminanz(hd_rgba[..., :3]), 1e-3))
    ha = hd_rgba[..., 3].astype(np.float32) / 255.0
    h0, b0 = w0.shape
    # guide at original resolution: alpha-weighted area mean of the HD luma
    hp = np.zeros((h0 * faktor, b0 * faktor), np.float32)
    ap = np.zeros_like(hp)
    hp[:H, :B], ap[:H, :B] = hl * ha, ha
    sh = hp.reshape(h0, faktor, b0, faktor).sum((1, 3))
    sa = ap.reshape(h0, faktor, b0, faktor).sum((1, 3))
    g0 = np.where(sa > 1e-3, sh / np.maximum(sa, 1e-3), 0.0)
    ys = (np.arange(H) + 0.5) / faktor - 0.5
    xs = (np.arange(B) + 0.5) / faktor - 0.5
    zaehler = np.zeros((H, B), np.float32)
    nenner = np.zeros((H, B), np.float32)
    r = int(np.ceil(2 * sigma_raum))
    yb, xb = np.floor(ys).astype(int), np.floor(xs).astype(int)
    for dy in range(-r + 1, r + 1):
        yy = np.clip(yb + dy, 0, h0 - 1)
        wy = np.exp(-0.5 * ((ys - (yb + dy)) / sigma_raum) ** 2)[:, None]
        for dx in range(-r + 1, r + 1):
            xx = np.clip(xb + dx, 0, b0 - 1)
            wx = np.exp(-0.5 * ((xs - (xb + dx)) / sigma_raum) ** 2)[None, :]
            gw = g0[yy][:, xx]
            mw = m0f[yy][:, xx]
            wl = np.exp(-0.5 * ((hl - gw) / sigma_luma) ** 2)
            gewicht = wy * wx * wl * mw
            zaehler += gewicht * w0[yy][:, xx]
            nenner += gewicht
    roh = np.where(nenner > 1e-6, zaehler / np.maximum(nenner, 1e-6), np.nan)
    # where the guide finds nothing (new HD details without counterpart): bilinear
    bil = hochziehen(w0, m0, faktor, hd_rgba, gefuehrt=False)
    return np.where(np.isnan(roh) | (nenner < 1e-3), bil, roh).astype(np.float32)


def karte_rampen(orig_rgba: np.ndarray, hd_rgba: np.ndarray, palette: np.ndarray, faktor: int,
                 gefuehrt: bool = True, bereich: float = W_BEREICH, **kw) -> np.ndarray:
    w0, m0 = karte_rampen_original(orig_rgba, palette, **kw)
    w = hochziehen(w0, m0, faktor, hd_rgba, gefuehrt=gefuehrt)
    return normieren(w, hd_rgba[..., 3].astype(np.float32) / 255.0, bereich)


LUMA_SIGMA = 1.0         # smoothing of the render luma (reference for 3D trees) in original pixels


def karte_luma(hd_rgba: np.ndarray, faktor: int, bereich: float = W_BEREICH, sigma: float = LUMA_SIGMA) -> np.ndarray:
    """Reference for rendered graphics without a painted counterpart (3D trees): the light is in the render itself, so
    log2 of the HD luma, smoothed over the silhouette (sigma in original pixels, removes leaf structure), relative to
    the median. Like map a, this only serves as reference for the light vector of hybrid d, not as the map itself."""
    alpha = hd_rgba[..., 3].astype(np.float32) / 255.0
    l2 = np.log2(np.maximum(luminanz(hd_rgba[..., :3]), 1e-3)).astype(np.float32)
    if sigma > 0:
        l2 = _norm_gauss(l2, (alpha >= ALPHA_MIN).astype(np.float32), sigma * faktor)
    return normieren(l2, alpha, bereich)


# ---------------------------------------------------------------- (b) Normals
def schattierung_nl(n: np.ndarray, licht: np.ndarray, ambient: float = AMBIENT) -> np.ndarray:
    nl = np.clip((n * np.asarray(licht, np.float32)).sum(-1), 0, 1)
    return ambient + (1 - ambient) * nl


def karte_normalen(n: np.ndarray, alpha: np.ndarray, licht=None, ambient: float = AMBIENT,
                   glatt: float = 0.0) -> np.ndarray:
    """Map from a normal map (view coordinates, x right, y up, z towards the viewer), alpha in 0..1."""
    licht = licht_sicht() if licht is None else licht
    s = schattierung_nl(n, licht, ambient)
    l2 = np.log2(np.maximum(s, 1e-3)).astype(np.float32)
    if glatt > 0:
        l2 = _norm_gauss(l2, (alpha >= ALPHA_MIN).astype(np.float32), glatt)
    return normieren(l2, alpha)


def normalen_aus_tiefe(disparitaet: np.ndarray, alpha: np.ndarray, glatt: float = 1.0) -> np.ndarray:
    """Normals from relative inverse depth (large = near). Scale: mean gradient in the sprite ≙ 45°."""
    m = (alpha >= ALPHA_MIN).astype(np.float32)
    d = _norm_gauss(disparitaet.astype(np.float32), m, glatt) if glatt > 0 else disparitaet.astype(np.float32)
    gy, gx = np.gradient(d)
    mag = np.sqrt(gx * gx + gy * gy)
    s = 1.0 / max(float(np.median(mag[m > 0])) if (m > 0).any() else 1.0, 1e-6)
    n = np.stack([-gx * s, gy * s, np.ones_like(d)], -1)
    return n / np.linalg.norm(n, axis=-1, keepdims=True)


def licht_anpassen(n: np.ndarray, w_ref: np.ndarray, alpha: np.ndarray) -> np.ndarray:
    """Least squares w_ref ≈ c0 + c·n over the silhouette: c is the light direction estimated from the painting times
    its strength (stops per unit normal)."""
    return licht_anpassen_gruppe([(n, w_ref, alpha)])


def licht_anpassen_gruppe(bilder: list[tuple[np.ndarray, np.ndarray, np.ndarray]]) -> np.ndarray:
    """One shared light vector (c0, c) for all images of an animation group (n, w_ref, alpha per image): least squares
    over the silhouettes of all images together, each image weighted by its area."""
    A, y = [], []
    for n, w_ref, alpha in bilder:
        m = alpha >= ALPHA_MIN
        A.append(np.concatenate([np.ones((int(m.sum()), 1), np.float32), n[m]], 1))
        y.append(w_ref[m])
    koeff, *_ = np.linalg.lstsq(np.concatenate(A, 0), np.concatenate(y, 0), rcond=None)
    return koeff.astype(np.float32)


def karte_hybrid(n: np.ndarray, w_ref: np.ndarray, alpha: np.ndarray, bereich: float = W_BEREICH,
                 koeff: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray]:
    """(d) Geometry from the normals, direction and strength of the light per sprite from the painted shading
    (w_ref, method a): w = c0 + c·n. Sharp at surface edges like b, calibrated like a. koeff: shared light vector of
    the animation group (licht_anpassen_gruppe), otherwise fitted per sprite."""
    k = licht_anpassen(n, w_ref, alpha) if koeff is None else np.asarray(koeff, np.float32)
    w = k[0] + (n * k[1:]).sum(-1)
    return normieren(w.astype(np.float32), alpha, bereich), k


# ---------------------------------------------------------------- (c) Silhouette
def normalen_silhouette(alpha: np.ndarray, faktor: int, wand: float = 0.75, woelbung: float = 0.6) -> np.ndarray:
    """Wall side from the slope of the lower contour per column, plus curvature from the blurred alpha."""
    a = (alpha >= ALPHA_MIN)
    H, B = a.shape
    spalten = a.any(0)
    unten = np.where(spalten, H - 1 - np.argmax(a[::-1], 0), 0).astype(np.float32)
    # slope over ±3 original pixels, empty columns take their neighbours' value
    xs = np.arange(B)
    if spalten.sum() >= 2:
        unten = np.interp(xs, xs[spalten], unten[spalten])
    r = 3 * faktor
    steig = (np.roll(unten, -r) - np.roll(unten, r)) / (2 * r)
    steig[:r], steig[-r:] = steig[r], steig[-r - 1]
    seite = np.clip(steig / 0.5, -1, 1)  # > 0: falls to the right = left wall (normal points left)
    n_wand = np.zeros((H, B, 3), np.float32)
    n_wand[..., 0] = -seite[None, :] * wand
    n_wand[..., 2] = 1.0
    h = _gauss(a.astype(np.float32), 3 * faktor)
    gy, gx = np.gradient(h * 3 * faktor)
    n = n_wand + np.stack([-gx * woelbung, gy * woelbung, np.zeros_like(h)], -1)
    return n / np.linalg.norm(n, axis=-1, keepdims=True)


def karte_silhouette(hd_rgba: np.ndarray, faktor: int, licht=None) -> np.ndarray:
    alpha = hd_rgba[..., 3].astype(np.float32) / 255.0
    return karte_normalen(normalen_silhouette(alpha, faktor), alpha, licht)


# ---------------------------------------------------------------- Test house with ground truth
def _flaechen_haus(b: float, t: float, h: float, dach: float, first_x: bool, kamin: bool):
    """Convex polygons (world) with normal and material. Footprint [0,b]×[0,t], wall height h, ridge height h+dach."""
    P = []
    # walls +X (right) and +Y (left); the others face away
    if first_x:   # ridge along X: gables at ±X, roof faces towards ±Y
        P.append(([(b, 0, 0), (b, t, 0), (b, t, h), (b, t / 2, h + dach), (b, 0, h)], (1, 0, 0), "wand"))
        P.append(([(0, t, 0), (b, t, 0), (b, t, h), (0, t, h)], (0, 1, 0), "wand"))
        nd = _norm((0, dach, t / 2))
        P.append(([(0, t, h), (b, t, h), (b, t / 2, h + dach), (0, t / 2, h + dach)], tuple(nd), "dach"))
        nd2 = _norm((0, -dach, t / 2))
        P.append(([(0, 0, h), (b, 0, h), (b, t / 2, h + dach), (0, t / 2, h + dach)], tuple(nd2), "dach"))
    else:         # ridge along Y: gables at ±Y, roof faces towards ±X
        P.append(([(b, 0, 0), (b, t, 0), (b, t, h), (b, 0, h)], (1, 0, 0), "wand"))
        P.append(([(0, t, 0), (b, t, 0), (b, t, h), (b / 2, t, h + dach), (0, t, h)], (0, 1, 0), "wand"))
        nd = _norm((dach, 0, b / 2))
        P.append(([(b, 0, h), (b, t, h), (b / 2, t, h + dach), (b / 2, 0, h + dach)], tuple(nd), "dach"))
        nd2 = _norm((-dach, 0, b / 2))
        P.append(([(0, 0, h), (0, t, h), (b / 2, t, h + dach), (b / 2, 0, h + dach)], tuple(nd2), "dach"))
    # door in the right wall (+X), slightly in front of it
    P.append(([(b + 0.01, t * 0.4, 0), (b + 0.01, t * 0.6, 0), (b + 0.01, t * 0.6, h * 0.7), (b + 0.01, t * 0.4, h * 0.7)],
              (1, 0, 0), "holz"))
    if kamin:
        x0, y0, s, z1 = b * 0.25, t * 0.55, min(b, t) * 0.14, h + dach * 1.15
        P.append(([(x0 + s, y0, 0), (x0 + s, y0 + s, 0), (x0 + s, y0 + s, z1), (x0 + s, y0, z1)], (1, 0, 0), "stein"))
        P.append(([(x0, y0 + s, 0), (x0 + s, y0 + s, 0), (x0 + s, y0 + s, z1), (x0, y0 + s, z1)], (0, 1, 0), "stein"))
        P.append(([(x0, y0, z1), (x0 + s, y0, z1), (x0 + s, y0 + s, z1), (x0, y0 + s, z1)], (0, 0, 1), "stein"))
    return P


def _wuerfel(b: float):
    return [([(b, 0, 0), (b, b, 0), (b, b, b), (b, 0, b)], (1, 0, 0), "wand"),
            ([(0, b, 0), (b, b, 0), (b, b, b), (0, b, b)], (0, 1, 0), "wand"),
            ([(0, 0, b), (b, 0, b), (b, b, b), (0, b, b)], (0, 0, 1), "dach")]


def _rastern(polys, groesse: tuple[int, int], skala: float, ursprung: tuple[float, float], ss: int = 1):
    """Z-buffer over convex polygons. Returns material ID (−1 empty), normals (view), world position."""
    H, B = groesse[1] * ss, groesse[0] * ss
    yy, xx = np.mgrid[0:H, 0:B].astype(np.float64)
    sx = (xx + 0.5) / ss / skala - ursprung[0]
    sy = -((yy + 0.5) / ss / skala - ursprung[1])     # screen up is positive
    tiefe = np.full((H, B), -np.inf)
    mat = np.full((H, B), -1, np.int32)
    nrm = np.zeros((H, B, 3))
    pos = np.zeros((H, B, 3))
    for i, (ecken, n, _) in enumerate(polys):
        nv = welt_zu_sicht(n)
        if nv[2] <= 1e-6:
            continue
        E = np.array([welt_zu_sicht(e) for e in ecken])
        innen = np.ones((H, B), bool)
        k = len(E)
        flaeche = sum(E[j, 0] * E[(j + 1) % k, 1] - E[(j + 1) % k, 0] * E[j, 1] for j in range(k))
        for j in range(k):
            p0, p1 = E[j], E[(j + 1) % k]
            kreuz = (p1[0] - p0[0]) * (sy - p0[1]) - (p1[1] - p0[1]) * (sx - p0[0])
            innen &= (kreuz * np.sign(flaeche)) >= -1e-9
        # depth on the plane: nv·(p − E0) = 0 → z
        z = E[0, 2] - (nv[0] * (sx - E[0, 0]) + nv[1] * (sy - E[0, 1])) / nv[2]
        neu = innen & (z > tiefe + 1e-6)
        tiefe[neu], mat[neu] = z[neu], i
        nrm[neu] = nv
        # world position: view point back-projected (orthonormal basis)
        P = sx[..., None] * _R + sy[..., None] * _U + z[..., None] * _C
        pos[neu] = P[neu]
    return mat, nrm, pos


_MATERIAL = {"wand": (0.78, 0.70, 0.58), "dach": (0.62, 0.24, 0.16), "holz": (0.40, 0.26, 0.14),
             "stein": (0.55, 0.53, 0.50)}
_MATERIAL_RAMPE = {"wand": range(192, 208), "dach": range(16, 26), "holz": range(80, 96), "stein": range(112, 128)}


def _rauschen(pos: np.ndarray, frequenz: float, seed: int) -> np.ndarray:
    """Deterministic value noise in world coordinates (texture stays attached to the surface)."""
    rng = np.random.default_rng(seed)
    g = rng.random((64, 64, 64)).astype(np.float32)
    q = np.floor(pos * frequenz).astype(np.int64) % 64
    return g[q[..., 0], q[..., 1], q[..., 2]] - 0.5


def synth_haus(palette: np.ndarray | None = None, faktor: int = 4, seed: int = 0, art: str = "haus",
               first_x: bool = True, licht_welt=LICHT_WELT) -> dict:
    """Test building with known ground truth: original (palette colours from material ramps, shading painted in) and
    HD version (×faktor, finer texture), plus normals, ground truth w and surface per HD pixel."""
    rng = np.random.default_rng(seed)
    if art == "wuerfel":
        polys = _wuerfel(10.0)
        groesse0, skala, urspr = (24, 24), 1.4, (8.6, 8.6)
    else:
        b, t = 12 + 4 * rng.random(), 9 + 3 * rng.random()
        polys = _flaechen_haus(b, t, 7 + 2 * rng.random(), 4 + 2 * rng.random(), first_x, kamin=True)
        groesse0, skala, urspr = (40, 36), 1.5, (8.5, 10.5)
    L = licht_sicht(licht_welt)
    namen = [p[2] for p in polys]
    out = {"polys": len(polys), "licht": L}
    for stufe, f in (("orig", 1), ("hd", faktor)):
        ss = 1 if stufe == "orig" else 2
        mat, nrm, pos = _rastern(polys, (groesse0[0] * f, groesse0[1] * f), skala * f, urspr, ss=ss)
        H, B = mat.shape
        sicht = mat >= 0
        s = schattierung_nl(nrm, L)
        alb = np.zeros((H, B, 3), np.float32)
        for i, nm in enumerate(namen):
            alb[mat == i] = _MATERIAL[nm]
        tex = 1 + (0.18 if stufe == "hd" else 0.10) * _rauschen(pos, 1.0 if stufe == "orig" else 3.0, seed + 7)
        lin = linear(np.round(alb * 255)) * (s * tex)[..., None]
        rgba = np.zeros((H, B, 4), np.uint8)
        if stufe == "orig":
            if palette is None:
                raise ValueError("synth_haus braucht die Palette für das Original")
            pal = np.asarray(palette, np.uint8).reshape(-1, 3)
            pl = luminanz(pal)
            ziel_l = lin @ np.array([0.2126, 0.7152, 0.0722], np.float32)
            idx = np.zeros((H, B), np.int64)
            for i, nm in enumerate(namen):
                m = mat == i
                kand = np.array(list(_MATERIAL_RAMPE[nm]))
                d = np.abs(pl[kand][None, :] - ziel_l[m][:, None])
                idx[m] = kand[d.argmin(1)]
            rgba[..., :3] = pal[idx]
            rgba[..., 3] = np.where(sicht, 255, 0)
        else:
            rgb = srgb8(lin)
            # 2× supersampling → area mean, soft alpha
            rgba_ss = np.concatenate([rgb, (sicht * 255).astype(np.uint8)[..., None]], -1).astype(np.float32)
            h2, b2 = H // 2, B // 2
            a = rgba_ss[..., 3].reshape(h2, 2, b2, 2).mean((1, 3))
            c = (rgba_ss[..., :3] * rgba_ss[..., 3:4]).reshape(h2, 2, b2, 2, 3).sum((1, 3)) / np.maximum(
                rgba_ss[..., 3].reshape(h2, 2, b2, 2).sum((1, 3)), 1)[..., None]
            rgba = np.concatenate([np.round(c), np.round(a)[..., None]], -1).astype(np.uint8)
            nrm = nrm[::2, ::2]
            mat = mat[::2, ::2]
            s = s[::2, ::2]
        out[stufe] = rgba
        out[stufe + "_normalen"] = nrm.astype(np.float32)
        out[stufe + "_flaeche"] = mat
        out[stufe + "_wahr"] = normieren(np.log2(np.maximum(s, 1e-3)).astype(np.float32),
                                         rgba[..., 3].astype(np.float32) / 255.0)
    out["flaechen"] = [(p[2], tuple(_norm(p[1]))) for p in polys]
    return out
