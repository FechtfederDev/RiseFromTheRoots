"""Draw snow onto a finished summer HD building without a model (winter buildings).

Game-independent: the core receives four images and their origins, namely the summer original, the winter original
(both small, palette colours), the summer HD image and the origins of the bitmaps (anchor point within the image).
From these it builds the winter HD image on the canvas of the winter original × factor. Numpy and Pillow only:

 1. ausrichten: both originals (and the HD image) are placed on the winter canvas by their origin. The outline changes
    by a few pixels in winter (snow is added, bushes are gone), the anchor point does not.
 2. masken: snow = winter pixels that are bright, weakly saturated and not warm (white to bluish grey) and that were
    darker or absent in summer. Removed = summer pixels missing in winter (bushes, grass at the base).
 3. zeichnen: the snow mask only determines where snow lies. It is upscaled to HD resolution, fitted to the HD
    geometry (guided filter with HD luminance as guide), broken up with noise at the edge and coloured as a snow cover
    (shape shading from the HD image, cool shadows, grain, darker lower edge, highlighted upper edge), with a soft drop
    shadow below the edge and icicles on downward-facing edges. Everything outside the mask stays the summer HD pixel
    for pixel; only removed plants are faded out.
 4. schatten: the building's shadow (separate bitmap) is aligned by its origin in the same way and adapted to the
    winter shape.

Deterministic: noise comes from a hash of the pixel coordinates and `seed`, never from a random generator.
"""

import numpy as np
from PIL import Image

STAERKEN = ("wie-original", "dick", "duenn")

# All values that determine the result. Changing them changes the recipe (rezept.py validates the parameters).
BASIS = {
    # masks (original pixels, colour values 0 to 255)
    "hell_min": 170,          # brightness from which a pixel can be snow
    "saett_max": 48,          # max - min of the channels: above this it is colour (wood, grass), not snow
    "kuehl_min": -8,          # minimum B - R: snow is neutral or bluish, wood and sand are warm
    "zuwachs_min": 18,        # winter must be this much brighter than the aligned summer (otherwise it is stone)
    "schatten_hell_min": 140, # snow shadow (bluish grey) counts if it borders on certain snow
    "schatten_kuehl_min": 4,  # minimum B - R for snow shadow
    "auswuchs": 0.0,          # snow cover grows by this many original pixels (wie-original 0, dick > 0), preferably upwards
    "oben_bevorzugt": 0.65,   # fraction of the growth that goes upwards instead of sideways
    # drawing (HD pixels unless stated otherwise)
    "guide_radius": 3,        # guided filter radius
    "guide_eps": 0.012,       # guided filter regularisation (brightness 0 to 1)
    "kante_weich": 0.16,      # width of the transition around the threshold (mask 0 to 1)
    "kante_rauschen": 0.22,   # displacement of the threshold by noise (mask 0 to 1)
    "kante_skala": 5.0,       # feature size of the edge noise in HD pixels
    "schnee_farbe": [244, 247, 252],
    "schatten_farbe": [176, 196, 226],   # cool snow in shadow
    "form_staerke": 0.55,     # how strongly the brightness of the HD building shapes the snow cover
    "form_sigma": 5.0,        # blur of this shape shading
    "koernung": 0.05,         # amplitude of the fine grain
    "rand_dunkel": 0.30,      # darkening at the lower edge of the snow cover
    "rand_licht": 0.12,       # brightening at the upper edge
    "rand_breite": 4.0,       # width of both edges
    "wurf_stark": 0.42,       # drop shadow of the snow edge on the surface below (0 = off)
    "wurf_versatz": 3,        # downward offset in HD pixels
    "wurf_weich": 2.2,
    "zapfen": 0.55,           # icicle density (0 = off)
    "zapfen_min": 5,          # length in HD pixels
    "zapfen_max": 17,
    "zapfen_breite": 3.0,
    "gruen_vor": 6,           # G above R and B from which an original pixel counts as plant
    "gras_aus": 1.0,          # replace removed plants (0 = off)
    "fuell_patch": 10,        # edge length of the patches when filling the plant area from the HD texture (HD pixels)
    "fuell_kandidaten": 800,  # donor patches per target patch (from evenly distributed hash positions)
    "fuell_ueberlapp": 2,     # overlap of neighbouring patches (HD pixels); short blend zone so fine detail is not averaged away
    "rand_glatt": 0.9,        # blur (original pixels) of the pixel staircase at the outline where plants are removed
    "fuell_ruhig": 1.0,       # donors only from the calmer part (quantile of the coarse colour edge strength; 1 = all)
    "fuell_grob": 4.0,        # blur (HD pixels) separating coarse colour and fine detail of the donors
    "fuell_art": "schnee",    # fill of the removed plant area: "schnee" (snow cover, no stone) or "spender" (patches from wall and rock)
    "fuell_hell": 0.90,       # base brightness of the snow fill (1 = full snow tone, below that cool shadow)
    "fuell_koernung": 0.04,   # fine grain of the snow fill (amplitude, 0 = smooth)
    "fuell_relief": 0.07,     # large hollows and drifts in the fill (amplitude, 0 = off), feature size fuell_relief_skala
    "fuell_relief_skala": 14.0,
    "fuell_form": 0.0,        # weight with which the (blurred) brightness of the winter original shapes the fill (0 = off)
    "fuell_breit": 11,        # snow fill only on areas at least this wide (radius, HD pixels; 0 = everywhere); narrow remains (ivy on walls) stay donors
    "fuell_dichte": 0.0,      # snow fill only where the winter original has at least this snow fraction nearby (radius fuell_dichte_r original pixels; 0 = off)
    "fuell_dichte_r": 2.5,
    "fuell_kontakt": 0.22,    # darkening of the fill where it meets wall and rock (contact shadow, 0 = off)
    "fuell_kontakt_breite": 3.5,
    "duenn_min_breite": 0,    # only snow pixels in horizontal runs of at least this length (original pixels; 0 = off): ledges and roofs, no wall streaks
    "duenn_anteil": 1.0,      # keep this upper fraction of each vertical run (1 = off): snow lies on top
    "duenn_deckel": 0.0,      # keep at most this fraction of the original snow mask (0 = off)
    "seed": 7,
}

DUENN = {"duenn_min_breite": 2, "duenn_anteil": 0.85, "duenn_deckel": 0.6, "kante_weich": 0.07, "kante_rauschen": 0.16,
         "wurf_stark": 0.22, "wurf_versatz": 2, "wurf_weich": 1.2, "zapfen": 0.2, "zapfen_max": 12, "form_staerke": 0.5}

DICK = {"auswuchs": 1.4, "form_staerke": 0.5, "kante_rauschen": 0.3, "wurf_stark": 0.5, "zapfen": 0.8,
        "zapfen_max": 22, "rand_dunkel": 0.34}


# Additional parameters missing from BASIS, so older recipes (without the key = off) remain complete
ZUSATZ: dict = {}

# Per-building overrides ("archiv/index" of the summer image) for one strength: defects of a single image are fixed by a
# rule instead of image coordinates. The recipe stores the resulting parameters per image.
AUSNAHMEN = {
    "rom_z/295": {"grund": "Roman fortress: the snow fill covered the ivy slope; it applies only where the winter "
                           "original has snow nearby",
                  "parameter": {"fuell_dichte": 0.3}},
}


def parameter(staerke: str = "wie-original", **ueber) -> dict:
    """Full parameter set of a strength ("wie-original", "dick" or "duenn"); `ueber` overrides individual fields."""
    if staerke not in STAERKEN:
        raise ValueError(f"Stärke {staerke}: erlaubt sind {', '.join(STAERKEN)}")
    p = {**BASIS, **{"dick": DICK, "duenn": DUENN}.get(staerke, {}), **ueber}
    unbekannt = set(p) - set(BASIS) - set(ZUSATZ)
    if unbekannt:
        raise ValueError(f"unbekannte Parameter: {sorted(unbekannt)}")
    return p


# ---------------------------------------------------------------- Helpers

def _gauss(a: np.ndarray, sigma: float) -> np.ndarray:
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


def _box(a: np.ndarray, r: int) -> np.ndarray:
    """Mean in a (2r+1)² window (summed-area table, edge extended)."""
    p = np.pad(a.astype(np.float64), r + 1, mode="edge")
    c = p.cumsum(0).cumsum(1)
    n = 2 * r + 1
    s = c[n:, n:] - c[:-n, n:] - c[n:, :-n] + c[:-n, :-n]
    return s[:a.shape[0], :a.shape[1]] / (n * n)


def _hoch(a: np.ndarray, f: int) -> np.ndarray:
    """Upscale a float field bicubically (Pillow) by factor f."""
    h, w = a.shape
    im = Image.fromarray(a.astype(np.float32), "F").resize((w * f, h * f), Image.BICUBIC)
    return np.asarray(im, dtype=np.float64)


def _lum(rgb: np.ndarray) -> np.ndarray:
    return rgb[..., 0] * 0.299 + rgb[..., 1] * 0.587 + rgb[..., 2] * 0.114


def _hash01(x: np.ndarray, y: np.ndarray, seed: int, salz: int) -> np.ndarray:
    """Deterministic noise in [0, 1) from integer coordinates (integer hash, no RNG state)."""
    h = (x.astype(np.uint64) * np.uint64(374761393) + y.astype(np.uint64) * np.uint64(668265263)
         + np.uint64(seed * 1442695040 + salz * 2654435761 + 1))
    h = (h ^ (h >> np.uint64(13))) * np.uint64(1274126177)
    h = h ^ (h >> np.uint64(16))
    return (h & np.uint64(0xFFFFFF)).astype(np.float64) / float(0x1000000)


def _wert_rauschen(h: int, w: int, skala: float, seed: int, salz: int) -> np.ndarray:
    """Smooth value noise in [0, 1] with feature size `skala` (HD pixels), bicubic from a hash grid."""
    gh, gw = int(np.ceil(h / skala)) + 3, int(np.ceil(w / skala)) + 3
    gy, gx = np.mgrid[0:gh, 0:gw]
    gitter = _hash01(gx, gy, seed, salz)
    im = Image.fromarray(gitter.astype(np.float32), "F").resize((int(gw * skala), int(gh * skala)), Image.BICUBIC)
    off = int(skala)
    a = np.asarray(im, dtype=np.float64)[off:off + h, off:off + w]
    return np.clip(a, 0, 1)


def _feld(a: np.ndarray, x0: int, y0: int, b: int, h: int) -> np.ndarray:
    """Crop [x0, x0+b) × [y0, y0+h), 0 outside."""
    out = np.zeros((h, b) + a.shape[2:], a.dtype)
    H, W = a.shape[:2]
    xa, ya, xb, yb = max(x0, 0), max(y0, 0), min(x0 + b, W), min(y0 + h, H)
    if xa < xb and ya < yb:
        out[ya - y0:yb - y0, xa - x0:xb - x0] = a[ya:yb, xa:xb]
    return out


# ---------------------------------------------------------------- 1. Alignment

def ausrichten(bild: np.ndarray, ursprung: tuple[int, int], ziel_ursprung: tuple[int, int],
               ziel_groesse: tuple[int, int], f: int = 1) -> np.ndarray:
    """Place an image (origin = anchor point within the image, in original pixels) onto the canvas (b, h) at anchor
    `ziel_ursprung`. f: scale of `bild` (HD image f > 1; origins stay in original pixels). Transparent outside."""
    ox, oy = (ziel_ursprung[0] - ursprung[0]) * f, (ziel_ursprung[1] - ursprung[1]) * f
    b, h = ziel_groesse
    # source pixel (x, y) lands at (x + ox, y + oy) → canvas crop in source coordinates
    return _feld(bild, -ox, -oy, b * f, h * f)


# ---------------------------------------------------------------- 2. Masks

def masken(sommer: np.ndarray, winter: np.ndarray, p: dict) -> dict:
    """Both images RGBA uint8 on the same (aligned) canvas. Returns {"schnee": bool, "entfernt": bool,
    "zuwachs_alpha": bool}. schnee: winter pixels with snow. entfernt: present in summer, absent in winter (plants).
    zuwachs_alpha: present in winter, absent in summer (snow extends beyond the summer outline)."""
    w = winter.astype(np.int32)
    s = sommer.astype(np.int32)
    wa, sa = w[..., 3] > 0, s[..., 3] > 0
    r, g, b = w[..., 0], w[..., 1], w[..., 2]
    lw, ls = _lum(w[..., :3]), _lum(s[..., :3])
    mx, mn = w[..., :3].max(-1), w[..., :3].min(-1)
    neutral = (mx - mn <= p["saett_max"]) & (b - r >= p["kuehl_min"])
    neu = ~sa | (lw - ls >= p["zuwachs_min"])
    sicher = wa & neutral & (lw >= p["hell_min"]) & neu
    # snow shadow: darker, bluish, only adjacent to certain snow (a few steps, until nothing more is added)
    schatten = wa & neutral & (lw >= p["schatten_hell_min"]) & (b - r >= p["schatten_kuehl_min"]) & neu & ~sicher
    schnee = sicher.copy()
    for _ in range(3):
        n = np.pad(schnee, 1)
        nachbar = n[:-2, 1:-1] | n[2:, 1:-1] | n[1:-1, :-2] | n[1:-1, 2:]
        neu_s = schatten & nachbar & ~schnee
        if not neu_s.any():
            break
        schnee |= neu_s
    gr_s = (s[..., 1] > s[..., 0] + p["gruen_vor"]) & (s[..., 1] > s[..., 2] + p["gruen_vor"])
    gr_w = (r_g := (g > r + p["gruen_vor"]) & (g > b + p["gruen_vor"]))
    gras = sa & gr_s & ~(wa & gr_w)
    return {"schnee": schnee, "entfernt": sa & ~wa, "zuwachs_alpha": wa & ~sa, "gras": gras}


# ---------------------------------------------------------------- 3. Drawing

def _auswuchs(maske: np.ndarray, r: float, oben: float) -> np.ndarray:
    """Dilate a mask (float 0/1, original pixels) by r pixels, `oben` of it upwards (snow piles up)."""
    if r <= 0:
        return maske
    h, w = maske.shape
    ri = int(np.ceil(r))
    p = np.pad(maske, ri)
    out = maske.copy()
    for dy in range(-ri, ri + 1):
        for dx in range(-ri, ri + 1):
            d = np.hypot(dx, dy)
            if d == 0 or d > ri + 1e-9:
                continue
            reichweite = r * (oben if dy > 0 else (1 - oben) if dy < 0 else 0.5) * 2 if dy != 0 else r * 0.5
            # dy > 0: the source lies further down, snow grows upwards (pixel takes snow from below)
            if d <= reichweite:
                out = np.maximum(out, p[ri + dy:ri + dy + h, ri + dx:ri + dx + w])
    return out


def _duenn(schnee: np.ndarray, p: dict) -> np.ndarray:
    """Thin a snow mask (original pixels, bool): keep only horizontal runs of at least `duenn_min_breite` (roofs,
    ledges, bases, no wall streaks), only the upper fraction `duenn_anteil` of each vertical run, and in total at most
    `duenn_deckel` of the input mask (the fraction is lowered until it fits)."""
    if p["duenn_min_breite"] <= 0 and p["duenn_anteil"] >= 1 and p["duenn_deckel"] <= 0:
        return schnee
    h, w = schnee.shape
    m = schnee.copy()
    n0 = max(int(schnee.sum()), 1)
    kb = int(p["duenn_min_breite"])
    if kb > 1:
        keep = np.zeros_like(m)
        for y in range(h):
            x = 0
            while x < w:
                if m[y, x]:
                    x2 = x
                    while x2 < w and m[y, x2]:
                        x2 += 1
                    if x2 - x >= kb:
                        keep[y, x:x2] = True
                    x = x2
                else:
                    x += 1
        m = keep
    anteil = float(p["duenn_anteil"])
    while True:
        out = np.zeros_like(m)
        if anteil >= 1:
            out = m.copy()
        else:
            for x in range(w):
                y = 0
                while y < h:
                    if m[y, x]:
                        y2 = y
                        while y2 < h and m[y2, x]:
                            y2 += 1
                        out[y:y + max(int(np.floor((y2 - y) * anteil + 0.5)), 1), x] = True
                        y = y2
                    else:
                        y += 1
        if p["duenn_deckel"] <= 0 or out.sum() <= p["duenn_deckel"] * n0 or anteil <= 0.31:
            break
        anteil -= 0.05
    # isolated pixels without neighbours are noise
    pad = np.pad(out, 1)
    nb = pad[:-2, 1:-1].astype(int) + pad[2:, 1:-1] + pad[1:-1, :-2] + pad[1:-1, 2:]
    return out & (nb >= 1)


def _grob_fuellen(rgb: np.ndarray, gueltig: np.ndarray, sigma: float) -> np.ndarray:
    """Let colour flow into invalid pixels (normalised convolution over growing radii; the finest radius with enough
    valid neighbours wins). Valid pixels keep their own value, blurred with `sigma`."""
    wgt = gueltig.astype(np.float64)
    out = np.zeros_like(rgb)
    fertig = np.zeros(gueltig.shape, bool)
    for s in (sigma, sigma * 2, sigma * 4, sigma * 8):
        # Gaussian at lower resolution, the large radii would be too expensive otherwise
        d = max(int(s // 4), 1)
        kl = lambda a: _gauss(a[::d, ::d], s / d)  # noqa: E731
        den = kl(wgt)
        num = np.stack([kl(rgb[..., c] * wgt) for c in range(3)], -1)
        up = lambda a: np.asarray(Image.fromarray(a.astype(np.float32), "F").resize(  # noqa: E731
            (wgt.shape[1], wgt.shape[0]), Image.BILINEAR), dtype=np.float64)
        den_u = up(den)
        col = np.stack([up(num[..., c]) for c in range(3)], -1) / np.maximum(den_u, 1e-6)[..., None]
        neu = ~fertig & (den_u > 0.25)
        out[neu] = col[neu]
        fertig |= neu
    mittel = rgb[gueltig].mean(0) if gueltig.any() else np.full(3, 0.5)
    out[~fertig] = mittel
    return out


def schnee_farbe(hell: np.ndarray, p: dict) -> np.ndarray:
    """Snow colour from brightness (1 = full snow tone, below that cool shadow), matching the snow cover itself."""
    sf, sh = np.array(p["schnee_farbe"]) / 255.0, np.array(p["schatten_farbe"]) / 255.0
    t = np.clip((1.0 - hell) / 0.5, 0, 1)[..., None]
    return np.clip((sf * (1 - t) + sh * t) * np.clip(hell, 0.6, 1.05)[..., None] ** 0.6, 0, 1)


def schnee_fuellen(rgb: np.ndarray, zone: np.ndarray, gueltig: np.ndarray, p: dict,
                   form: np.ndarray | None = None) -> np.ndarray:
    """Turn the pixels in `zone` into a calm snow cover in the tone of the building's snow cover (instead of patches
    from wall and rock): base tone, fine grain, shallow hollows (value noise), optionally the blurred brightness of the
    winter original (`form`, where the artists drew the snow slope) and a contact shadow where the area meets wall and
    rock. Soft transition at the zone border. Deterministic (hash noise)."""
    H, W = zone.shape
    hell = np.full((H, W), p["fuell_hell"])
    if p["fuell_relief"] > 0:
        r = _wert_rauschen(H, W, p["fuell_relief_skala"], p["seed"], 31) * 0.7 + _wert_rauschen(H, W, p["fuell_relief_skala"] / 2.5, p["seed"], 32) * 0.3
        hell = hell + (r - 0.5) * 2 * p["fuell_relief"]
    if p["fuell_koernung"] > 0:
        hell = hell + (_wert_rauschen(H, W, 1.8, p["seed"], 33) - 0.5) * 2 * p["fuell_koernung"]
    if form is not None and p["fuell_form"] > 0:
        z = zone.astype(np.float64)
        mittel = (form * z).sum() / max(z.sum(), 1.0)
        hell = hell + p["fuell_form"] * np.clip(form / max(mittel, 1e-3) - 1, -0.6, 0.6)
    if p["fuell_kontakt"] > 0:
        fest = (gueltig & ~zone).astype(np.float64)
        kontakt = np.clip(_gauss(fest, p["fuell_kontakt_breite"]) * 2.0, 0, 1)
        hell = hell - p["fuell_kontakt"] * kontakt
    fuell = schnee_farbe(np.clip(hell, 0.4, 1.06), p)
    weich = np.clip(_gauss(zone.astype(np.float64), 1.0) * 1.4, 0, 1)
    return np.clip(rgb * (1 - weich[..., None]) + fuell * weich[..., None], 0, 1)


def pflanzen_fuellen(rgb: np.ndarray, zone: np.ndarray, gueltig: np.ndarray, p: dict,
                     form: np.ndarray | None = None, dichte: np.ndarray | None = None) -> np.ndarray:
    """Fill the pixels in `zone` (bool) of an HD image (float 0..1, H×W×3) from the texture of the valid pixels. The
    coarse colour flows in from the zone border; fine detail comes from the patches whose coarse colour fits best
    (donors from wall and rock of the same building). Deterministic (hash instead of a random generator)."""
    if p["fuell_art"] == "schnee":
        r = int(p["fuell_breit"])
        if r <= 0:
            return schnee_fuellen(rgb, zone, gueltig, p, form)
        # wide areas: opening of the zone (erosion, then dilation), then close holes in it (dark remains in the slope)
        kern_ = _box(zone.astype(np.float64), r) > 0.98
        breit = _box(kern_.astype(np.float64), r) > 0.02
        breit &= _box(zone.astype(np.float64), 3) > 0.05
        if dichte is not None and p["fuell_dichte"] > 0:
            breit &= dichte >= p["fuell_dichte"]
        zu = _box((_box(breit.astype(np.float64), 6) > 0.02).astype(np.float64), 6) > 0.98
        breit = breit | (zu & (_box(breit.astype(np.float64), 12) > 0.6))
        rest = zone & ~breit
        out = schnee_fuellen(rgb, breit, gueltig & ~breit, p, form)
        if rest.any():
            q = dict(p, fuell_art="spender")
            sp = pflanzen_fuellen(out, rest, gueltig & ~breit, q)
            wr = np.clip(_gauss(rest.astype(np.float64), 1.0) * 1.4, 0, 1)
            out = out * (1 - wr[..., None]) + sp * wr[..., None]
        return out
    H, W = zone.shape
    P = int(p["fuell_patch"])
    sig = p["fuell_grob"]
    grob = _grob_fuellen(rgb, gueltig, sig)        # defined everywhere: valid = blurred, zone = flowed in
    wg = gueltig.astype(np.float64)
    gn = _gauss(wg, sig)
    gg = np.stack([_gauss(rgb[..., c] * wg, sig) for c in range(3)], -1) / np.maximum(gn, 1e-3)[..., None]
    fein = rgb - gg                                 # fine detail of the donors (valid only there)
    # donor positions: whole patch valid and coarse colour reliable
    ok = (_box(wg, P // 2) > 0.995)
    q = p["fuell_ruhig"]
    if q < 1:
        # patches over strong edges (battlements, joints, door frames) would be visible as donors: only calm spots
        gly, glx = np.gradient(_lum(gg))
        unruhe = _box(np.hypot(glx, gly), P // 2)
        if ok.any():
            ok &= unruhe <= np.quantile(unruhe[ok], q)
    cy, cx = np.nonzero(ok[P // 2:H - P // 2 - 1, P // 2:W - P // 2 - 1])
    cy, cx = cy + P // 2, cx + P // 2
    if len(cy) < 20:
        return rgb
    ov = int(np.clip(p["fuell_ueberlapp"], 1, P - 1))
    stride = max(P - ov, 1)
    acc = np.zeros_like(rgb)
    wacc = np.zeros((H, W))
    fenster1 = np.minimum(1.0, (np.arange(P) + 0.5) / ov)             # trapezoid: short ramp, otherwise full weight
    fenster1 = np.minimum(fenster1, fenster1[::-1])
    fenster = np.outer(fenster1, fenster1)
    K = int(p["fuell_kandidaten"])
    ks = np.arange(K)
    pi = 0
    ys_ = sorted(set(list(range(0, H - P + 1, stride)) + [H - P]))
    xs_ = sorted(set(list(range(0, W - P + 1, stride)) + [W - P]))
    for y0 in ys_:
        for x0 in xs_:
            pi += 1
            zp = zone[y0:y0 + P, x0:x0 + P]
            if not zp.any():
                continue
            ziel = grob[y0:y0 + P, x0:x0 + P]
            h = _hash01(ks + pi * 7919, ks * 0 + 3, p["seed"], 21)
            sel = (h * len(cy)).astype(int)
            yy, xx = cy[sel], cx[sel]
            oy, ox = np.mgrid[0:P, 0:P]
            iy = (yy[:, None, None] - P // 2 + oy[None])
            ix = (xx[:, None, None] - P // 2 + ox[None])
            sp_grob = gg[iy, ix]
            d = ((sp_grob - ziel[None]) ** 2).sum((1, 2, 3))
            b = int(np.argmin(d))
            patch = ziel + fein[iy[b], ix[b]]
            wgt = fenster * (0.05 + zp)
            acc[y0:y0 + P, x0:x0 + P] += patch * wgt[..., None]
            wacc[y0:y0 + P, x0:x0 + P] += wgt
    fuell = np.where(wacc[..., None] > 1e-6, acc / np.maximum(wacc, 1e-6)[..., None], grob)
    weich = np.clip(_gauss(zone.astype(np.float64), 1.0) * 1.4, 0, 1)
    # inside the zone from patches, sliding towards the original at the border
    return np.clip(rgb * (1 - weich[..., None]) + np.clip(fuell, 0, 1) * weich[..., None], 0, 1)


def _zapfen(rand_unten: np.ndarray, p: dict, f: int) -> np.ndarray:
    """Icicles as an alpha field (HD): rand_unten = HD mask of pixels where the snow edge points downwards."""
    h, w = rand_unten.shape
    out = np.zeros((h, w))
    if p["zapfen"] <= 0:
        return out
    ys, xs = np.nonzero(rand_unten)
    if len(xs) == 0:
        return out
    # each column once only: the lowest edge pixel of the column starts an icicle
    unten = {}
    for y, x in zip(ys, xs):
        if x not in unten or y > unten[x]:
            unten[x] = y
    breite = p["zapfen_breite"]
    xs_s = np.array(sorted(unten))
    zufall = _hash01(xs_s, xs_s * 0, p["seed"], 11)
    laenge_z = _hash01(xs_s, xs_s * 0, p["seed"], 12)
    cluster = _wert_rauschen(1, w, 9.0, p["seed"], 13)[0]  # icicles sit in groups, not equally dense everywhere
    for x, z, lz in zip(xs_s, zufall, laenge_z):
        # icicles grow from a row of columns: only every `breite`-th column is a candidate, grouping via noise
        if x % int(round(breite)) != 0:
            continue
        if z > p["zapfen"] * (0.35 + 1.3 * cluster[x]):
            continue
        y0 = unten[x]
        laenge = p["zapfen_min"] + (p["zapfen_max"] - p["zapfen_min"]) * lz ** 1.5
        for dy in range(int(laenge) + 1):
            t = dy / max(laenge, 1)
            halb = breite * 0.5 * (1 - t) ** 0.8
            y = y0 + dy + 1
            if y >= h:
                break
            xa, xb = int(np.floor(x - halb)), int(np.ceil(x + halb))
            for xx in range(xa, xb + 1):
                if 0 <= xx < w:
                    cov = np.clip(halb + 0.5 - abs(xx - x), 0, 1)
                    out[y, xx] = max(out[y, xx], cov)
    return out


def schnee_zeichnen(hd: np.ndarray, winter: np.ndarray, m: dict, p: dict, f: int) -> tuple[np.ndarray, dict]:
    """Summer HD image (RGBA uint8, aligned to the winter canvas × f), winter original (RGBA, 1×) and masks (1×).
    Returns (winter HD RGBA uint8, metrics). Metrics: schnee_alpha (HD, float, fraction), hd_alpha_original (bool)
    for the silhouette check."""
    H, W = hd.shape[:2]
    rgb = hd[..., :3].astype(np.float64) / 255.0
    alpha = hd[..., 3].astype(np.float64) / 255.0
    lum = _lum(rgb)

    # --- remove plants: green summer pixels that are no longer plants in winter. The area is not replaced with the
    # winter original (pixel art, would look blurry) but filled from the texture of the HD wall and rock of the same
    # building (pflanzen_fuellen): coarse colour from the border, fine detail from matching patches.
    weg = _auswuchs((m["gras"] | m["entfernt"]).astype(np.float64), 1.0, 0.5)
    entf = np.clip(_hoch(_gauss(weg, 0.5), f) * 1.5 - 0.1, 0, 1)
    # real plant green (saturated): grey-green stone with a slight green tint does not count
    gruen_roh = ((rgb[..., 1] > rgb[..., 0] * 1.15) & (rgb[..., 1] > rgb[..., 2] * 1.10)
                 & (rgb[..., 1] - np.maximum(rgb[..., 0], rgb[..., 2]) > 0.04) & (alpha > 0))
    gruen = _gauss((gruen_roh & (entf > 0.3)).astype(np.float64), 2.5) > 0.2     # closes dark holes in the bush
    zone = ((entf > 0.3) & gruen & (alpha > 0)) if p["gras_aus"] > 0 else np.zeros(alpha.shape, bool)
    wa = winter[..., 3].astype(np.float64) / 255.0
    # winter alpha ×f without pixel staircase: blur over about one original pixel, then sharpen again at the 0.5 threshold
    wa_h = np.clip((_gauss(np.repeat(np.repeat(wa, f, 0), f, 1), p["rand_glatt"] * f) - 0.5) * 2.5 + 0.5, 0, 1)
    if zone.any():
        zone = _gauss(zone.astype(np.float64), 1.5) > 0.2          # include the green fringe of the plants
        gueltig = (alpha > 0.95) & (_gauss((gruen_roh | zone).astype(np.float64), 2.0) < 0.03)
        form = None
        if p["fuell_form"] > 0:
            wl = _lum(np.repeat(np.repeat(winter[..., :3].astype(np.float64) / 255.0, f, 0), f, 1))
            form = _gauss(wl, 0.9 * f)
        dichte = _gauss(_hoch(m["schnee"].astype(np.float64), f), p["fuell_dichte_r"] * f)
        rgb = pflanzen_fuellen(rgb, zone, gueltig, p, form, dichte)
        # where the winter original is empty, there was only the plant: it disappears including its alpha
        alpha = np.where(zone, alpha * wa_h, alpha)
    lum = _lum(rgb)

    # --- snow mask: growth in original pixels, then upscale and fit to the HD geometry
    base = _auswuchs(_duenn(m["schnee"], p).astype(np.float64), p["auswuchs"], p["oben_bevorzugt"])
    base = _gauss(base, 0.5)
    hoch = np.clip(_hoch(base, f), 0, 1)
    # guided filter: HD luminance guides the edge, snow follows the building's edges instead of the pixel staircase
    guide = _gauss(lum * alpha, 0.8)
    r_ = p["guide_radius"]
    mg, mp = _box(guide, r_), _box(hoch, r_)
    cov = _box(guide * hoch, r_) - mg * mp
    var = _box(guide * guide, r_) - mg * mg
    a = cov / (var + p["guide_eps"])
    b_ = mp - a * mg
    gef = np.clip(_box(a, r_) * guide + _box(b_, r_), 0, 1)
    gef = np.clip(0.55 * hoch + 0.45 * gef, 0, 1)
    ys, xs = np.mgrid[0:H, 0:W]
    rausch = _wert_rauschen(H, W, p["kante_skala"], p["seed"], 1) * 0.65 + _wert_rauschen(H, W, p["kante_skala"] / 2.2, p["seed"], 2) * 0.35
    schwelle = 0.5 + (rausch - 0.5) * 2 * p["kante_rauschen"]
    weich = max(p["kante_weich"], 1e-3)
    dichte = np.clip((gef - schwelle) / weich + 0.5, 0, 1)
    # snow lies only on the building (summer HD alpha) or where the winter original already has snow beyond the summer
    # outline (growth, icicles); otherwise the cover would grow into the air with `auswuchs`
    erlaubt = np.clip(alpha + _hoch(m["zuwachs_alpha"].astype(np.float64), f)
                      + _hoch(m["schnee"].astype(np.float64), f), 0, 1)
    hd_alpha_ref = alpha.copy()
    flaeche = np.clip(dichte * erlaubt, 0, 1)

    # --- colouring
    inn = flaeche > 0.5
    gy, gx = np.gradient(_gauss(flaeche, p["rand_breite"] * 0.5))
    # gy > 0: snow increases downwards, the edge above is the upper edge; gy < 0: lower edge of the cover
    norm = np.hypot(gx, gy) + 1e-6
    oberkante = np.clip(gy / norm, 0, 1) * np.clip(norm * p["rand_breite"] * 4, 0, 1)
    unterkante = np.clip(-gy / norm, 0, 1) * np.clip(norm * p["rand_breite"] * 4, 0, 1)
    form = _gauss(lum, p["form_sigma"])
    mit = np.clip(flaeche, 0.02, 1)
    mittel = (form * mit).sum() / mit.sum() if mit.sum() > 0 else 0.5
    rel = np.clip(form / max(mittel, 1e-3), 0.3, 1.6)
    hell = np.clip(1 - p["form_staerke"] * (1 - rel), 0.45, 1.05)
    koern = (_wert_rauschen(H, W, 1.8, p["seed"], 3) - 0.5) * 2 * p["koernung"]
    hell = np.clip(hell + koern + p["rand_licht"] * oberkante - p["rand_dunkel"] * unterkante, 0.35, 1.08)
    sf, sh = np.array(p["schnee_farbe"]) / 255.0, np.array(p["schatten_farbe"]) / 255.0
    t = np.clip((1.0 - hell) / 0.5, 0, 1)[..., None]
    schnee_rgb = sf * (1 - t) + sh * t
    schnee_rgb = np.clip(schnee_rgb * np.clip(hell, 0.6, 1.05)[..., None] ** 0.6, 0, 1)

    # --- drop shadow of the edge on the surface below
    out_rgb = rgb.copy()
    if p["wurf_stark"] > 0:
        v = int(p["wurf_versatz"])
        versetzt = np.zeros_like(flaeche)
        versetzt[v:] = flaeche[:H - v] if v > 0 else flaeche
        wurf = np.clip(_gauss(versetzt, p["wurf_weich"]) - flaeche, 0, 1) * alpha
        dunkel = 1 - p["wurf_stark"] * wurf
        out_rgb = out_rgb * dunkel[..., None] * (1 - 0.08 * wurf[..., None]) + sh * 0.0
        out_rgb = out_rgb + (np.array([0.55, 0.65, 0.85]) * 0.05) * wurf[..., None]

    # --- icicles: lower edges of the cover (nothing in the mask below, but building or snow edge)
    inn_b = inn
    unter = np.zeros_like(inn_b)
    unter[:-1] = inn_b[:-1] & ~inn_b[1:]
    # icicles hang in front of the building, not in the air: only where the building is a few pixels below
    v = max(int(p["zapfen_min"]), 1)
    darunter = np.zeros_like(inn_b)
    darunter[:-v] = alpha[v:] > 0.5
    unter &= darunter
    zap = _zapfen(unter, p, f)
    zap = np.clip(zap * (1 - flaeche), 0, 1)

    # --- compositing
    fl = flaeche[..., None]
    rgb_o = out_rgb * (1 - fl) + schnee_rgb * fl
    zap_rgb = np.array([0.80, 0.90, 0.98]) * (0.78 + 0.22 * _wert_rauschen(H, W, 2.5, p["seed"], 4))[..., None]
    zapf = zap[..., None] * 0.9
    rgb_o = rgb_o * (1 - zapf) + zap_rgb * zapf
    a_o = np.maximum(alpha, np.maximum(flaeche, zap * 0.9))
    res = np.zeros((H, W, 4), np.uint8)
    res[..., :3] = np.clip(rgb_o * 255 + 0.5, 0, 255).astype(np.uint8)
    res[..., 3] = np.clip(a_o * 255 + 0.5, 0, 255).astype(np.uint8)
    res[..., :3] = np.where(res[..., 3:4] > 0, res[..., :3], 0)
    return res, {"schnee": flaeche, "zapfen": zap, "alpha_vor": hd_alpha_ref, "zone": zone}


# ---------------------------------------------------------------- 4. Shadow and player layer

def schatten_anpassen(sommer_o: np.ndarray, winter_o: np.ndarray, hd: np.ndarray, f: int) -> np.ndarray:
    """Shadow: summer HD shadow (RGBA, aligned to the canvas of the winter shadow × f); originals aligned, 1×. Where the
    winter shadow exists but the summer HD shadow does not (the shape got wider in winter), the blurred winter shadow
    fills in at the HD shadow's mean opacity. Where only summer had shadow, it disappears. The shape thus follows the
    winter original, the softness the HD shadow."""
    wa = _hoch((winter_o[..., 3] > 0).astype(np.float64), f)
    sa = _hoch((sommer_o[..., 3] > 0).astype(np.float64), f)
    ha = hd[..., 3].astype(np.float64) / 255.0
    if (sa > 0.5).sum() == 0:
        return hd.copy()
    ref = float(np.median(ha[sa > 0.5])) if (ha[sa > 0.5] > 0).any() else 1.0
    farbe = hd[..., :3][ha > 0]
    mittel = farbe.mean(0) if len(farbe) else np.zeros(3)
    fuell = _gauss(wa, 0.8 * f / 2) * ref
    neu = np.where(sa > 0.5, ha, fuell)
    neu = neu * np.clip(_gauss(wa, 0.6 * f / 2) * 1.8, 0, 1)
    out = hd.copy()
    leer = ha == 0
    out[..., :3] = np.where(leer[..., None], mittel.astype(np.uint8), hd[..., :3])
    out[..., 3] = np.clip(neu * 255 + 0.5, 0, 255).astype(np.uint8)
    return out


def spieler_anpassen(spieler: np.ndarray, schnee_alpha: np.ndarray) -> np.ndarray:
    """Player colour layer (greyscale, aligned): the mask disappears where snow lies (snow covers it)."""
    return (spieler.astype(np.float64) * np.clip(1 - 1.4 * schnee_alpha, 0, 1)).astype(np.uint8)


# ---------------------------------------------------------------- Metrics

def kantenenergie(rgb: np.ndarray, maske: np.ndarray) -> float:
    """Sharpness: mean gradient magnitude (brightness 0..255, central differences) over the pixels of `maske` (bool)
    whose four neighbours are also in the mask (the mask border does not count as an edge). Blurry areas score lower."""
    l = _lum(rgb[..., :3].astype(np.float64))
    gy, gx = np.gradient(l)
    g = np.hypot(gx, gy)
    m = maske.astype(bool).copy()
    inn = m.copy()
    inn[1:] &= m[:-1]; inn[:-1] &= m[1:]; inn[:, 1:] &= m[:, :-1]; inn[:, :-1] &= m[:, 1:]
    return float(g[inn].mean()) if inn.any() else 0.0


def silhouette_iou(a: np.ndarray, b: np.ndarray, schwelle: float = 0.5) -> float:
    """Intersection over union of the alpha masks (RGBA uint8, same size)."""
    x, y = a[..., 3] / 255.0 >= schwelle, b[..., 3] / 255.0 >= schwelle
    u = (x | y).sum()
    return float((x & y).sum() / u) if u else 1.0


# ---------------------------------------------------------------- 5. Whole building
# Shared by the asset pipeline and the setup (kern_rfr/winterbau.py), so both produce identical pixels.

def dilatieren(m: np.ndarray, r: int) -> np.ndarray:
    """Square dilation of a bool mask by r pixels."""
    pad = np.pad(m, r)
    h, w = m.shape
    out = np.zeros_like(m)
    for dy in range(2 * r + 1):
        for dx in range(2 * r + 1):
            out |= pad[dy:dy + h, dx:dx + w]
    return out


def _hoch_b(m: np.ndarray, f: int) -> np.ndarray:
    return np.repeat(np.repeat(m, f, 0), f, 1)


def gebaeude(sommer_o: np.ndarray, s_ursprung: tuple[int, int], winter_o: np.ndarray, w_ursprung: tuple[int, int],
             hd: np.ndarray, f: int, p: dict, spieler: np.ndarray | None = None) -> dict:
    """Winter HD of a building on the canvas of the winter original ×f. Inputs: summer and winter original (RGBA,
    small) with origin, summer HD (RGBA ×f, same origin as the summer original), optionally the player layer of the
    summer HD (L ×f). Returns {bild, spieler (or None), masse, zone, rest}; metrics as in `herkunft.masse` of the
    package log."""
    wgr = (int(winter_o.shape[1]), int(winter_o.shape[0]))
    s_al = ausrichten(sommer_o, s_ursprung, w_ursprung, wgr)
    hd_al = ausrichten(hd, s_ursprung, w_ursprung, wgr, f)
    m = masken(s_al, winter_o, p)
    res, info = schnee_zeichnen(hd_al, winter_o, m, p, f)

    w_hd_alpha = np.asarray(Image.fromarray(winter_o[..., 3]).resize((wgr[0] * f, wgr[1] * f), Image.NEAREST))
    iou = silhouette_iou(res, np.dstack([res[..., :3], w_hd_alpha]))
    schnee_hd = info["schnee"] > 0.5
    ausserhalb = ~(dilatieren(schnee_hd, 3) | (info["zapfen"] > 0.02) | dilatieren(_hoch_b(m["gras"] | m["entfernt"], f), 6))
    a_neu, a_alt = res[..., 3].astype(int), hd_al[..., 3].astype(int)
    aussen = float((np.abs(a_neu - a_alt)[ausserhalb] <= 2).mean()) if ausserhalb.any() else 1.0
    masse = {"silhouette_iou": round(iou, 4), "silhouette_aussen": round(aussen, 4),
             "schnee_anteil": round(float(schnee_hd.sum() / max((res[..., 3] > 127).sum(), 1)), 4),
             "abdeckung": round(float(schnee_hd.sum() / max(m["schnee"].sum() * f * f, 1)), 4)}
    # sharpness of the filled plant area relative to the unchanged building (1 = as sharp as the wall)
    zone = info["zone"] & (res[..., 3] > 250) & ~dilatieren(schnee_hd, 2)
    rest = (res[..., 3] > 250) & ~dilatieren(info["zone"], 4) & ~dilatieren(schnee_hd, 3) & ~dilatieren(info["zapfen"] > 0.02, 2)
    if zone.sum() > 200 and rest.sum() > 200:
        masse["fuell_schaerfe"] = round(kantenenergie(res, zone) / max(kantenenergie(res, rest), 1e-6), 3)
        masse["fuell_flaeche"] = int(zone.sum())
    sp = None
    if spieler is not None:
        sp_al = ausrichten(spieler[..., None], s_ursprung, w_ursprung, wgr, f)[..., 0]
        sp = spieler_anpassen(sp_al, info["schnee"])
    return {"bild": res, "spieler": sp, "masse": masse, "zone": zone, "rest": rest}


def schatten(sommer_o: np.ndarray, s_ursprung: tuple[int, int], winter_o: np.ndarray, w_ursprung: tuple[int, int],
             hd: np.ndarray, f: int, gleich: bool) -> np.ndarray:
    """Shadow of the winter building: summer HD shadow on the canvas of the winter shadow; unchanged if both originals
    are equal (`gleich`, checksum), otherwise adapted to the winter shape (`schatten_anpassen`)."""
    wsg = (int(winter_o.shape[1]), int(winter_o.shape[0]))
    hd_sa = ausrichten(hd, s_ursprung, w_ursprung, wsg, f)
    if gleich:
        return hd_sa
    return schatten_anpassen(ausrichten(sommer_o, s_ursprung, w_ursprung, wsg), winter_o, hd_sa, f)


def tuer(sommer_hd: np.ndarray, s_ursprung: tuple[int, int], w_ursprung: tuple[int, int], w_groesse: tuple[int, int],
         f: int) -> np.ndarray:
    """Open door of the winter building: the summer HD door image placed on the canvas of the winter door graphic,
    pixels unchanged."""
    return ausrichten(sommer_hd, s_ursprung, w_ursprung, w_groesse, f)
