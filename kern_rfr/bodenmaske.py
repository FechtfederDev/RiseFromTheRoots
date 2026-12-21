"""Ground mask per building graphic (method `palette-bereich`).

Computes which pixels of a building graphic are ground and rebuilds the masks of the recipe block `bodenmaske` during
setup. The same functions are used by the asset pipeline. Only numpy and Pillow.

Method: ground pixels of the original (polygon `bereich`, palette ranges `farben`, only regions at the lower
silhouette, small holes closed) are scaled by the package factor onto the HD image with a soft margin. From that, at
half resolution: `bodenmaske` (L, 255 = ground), `hoehe` (L, column height in steps of HOEHE_SCHRITT) and, for grass
bases or sand areas, `bodenfarbe` (LA). The package image itself is not modified, so the `soll` of block `sommer`
remains valid.

Recipe block: `parameter` (= bodenmaske.parameter(profil) and `ausser`), per target the original
(`ziel.pixel_sha256`), `faktor`, `quelle.bild` (pixel checksum of the HD image) and `soll` per field. `anwenden`
computes each mask on the setup's image and compares it with `soll`; for a custom image (pixels differ from the
source) the mask is still used and follows the alpha of that image. If the original is missing or its size does not
match, only that graphic gets no mask (same as without mask, no abort)."""
import hashlib
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from kern_rfr import texte, wandlicht

VERFAHREN = "palette-bereich"
FASSUNG = 1
# colour "gruen" in `farben`: G exceeds R and B by at least this many levels (RGB of the original)
GRUEN_VORSPRUNG = 6
# height in world pixels per step (contract with the fork's G-buffer; a self-test checks the values match)
HOEHE_SCHRITT = 0.5
# checksum mode per field
FELDER = {"bodenmaske": "L", "hoehe": "L", "bodenfarbe": "LA", "bodenfleck": "RGBA", "koerper": "RGBA"}


def pixel_sha(a: np.ndarray) -> str:
    """Pixel checksum (size plus raw bytes; L, LA or RGBA as in the array)."""
    return hashlib.sha256(f"{a.shape[1]}x{a.shape[0]}:".encode() + np.ascontiguousarray(a).tobytes()).hexdigest()


# ------------------------------------------------------------------------------------------------ Original mask
def gebiete(kandidat: np.ndarray) -> list[np.ndarray]:
    """Connected regions (8-neighbourhood) as lists of (y, x)."""
    H, W = kandidat.shape
    gesehen = np.zeros_like(kandidat, bool)
    out = []
    for y0, x0 in zip(*np.nonzero(kandidat)):
        if gesehen[y0, x0]:
            continue
        gesehen[y0, x0] = True
        q, pix = [(y0, x0)], []   # stack instead of queue: same set, order does not matter
        while q:
            y, x = q.pop()
            pix.append((y, x))
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    ny, nx = y + dy, x + dx
                    if 0 <= ny < H and 0 <= nx < W and kandidat[ny, nx] and not gesehen[ny, nx]:
                        gesehen[ny, nx] = True
                        q.append((ny, nx))
        out.append(np.array(pix))
    return out


def maske_original(rgba: np.ndarray, spec: dict, palette: np.ndarray | None, p: dict) -> np.ndarray:
    """Ground pixels of the original (bool, sprite size) according to spec (bereich, farben); p: parameters
    (loch_max, farben)."""
    deckend = rgba[..., 3] > 0
    H, W = deckend.shape
    kandidat = deckend.copy()
    if spec.get("bereich"):
        poly = Image.new("L", (W, H), 0)
        ImageDraw.Draw(poly).polygon([tuple(q) for q in spec["bereich"]], fill=1)
        kandidat &= np.asarray(poly, bool)
    if spec.get("farben"):
        idx = wandlicht.palettenindex(rgba[..., :3], palette)
        passt = np.zeros_like(deckend)
        for name in spec["farben"]:
            if name == "gruen":  # every green pixel (moss, ivy, grass also outside the grass ramp)
                r, g, b = (rgba[..., c].astype(int) for c in range(3))
                passt |= (g > r + GRUEN_VORSPRUNG) & (g > b + GRUEN_VORSPRUNG)
                continue
            for a, b in p["farben"][name]:
                passt |= (idx >= a) & (idx <= b)
        kandidat &= passt
    # lower silhouette: transparent pixel or image border directly below
    unten = np.ones_like(deckend)
    unten[:-1] = ~deckend[1:]
    maske = np.zeros_like(deckend)
    for g in gebiete(kandidat):
        if unten[g[:, 0], g[:, 1]].any():
            maske[g[:, 0], g[:, 1]] = True
    # close small holes in the ground (not the area outside the sprite)
    for g in gebiete(deckend & ~maske):
        if len(g) <= p["loch_max"] and not unten[g[:, 0], g[:, 1]].any():
            ys, xs = g[:, 0], g[:, 1]
            rand = np.zeros_like(deckend)
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    rand[np.clip(ys + dy, 0, H - 1), np.clip(xs + dx, 0, W - 1)] = True
            rand[ys, xs] = False
            if maske[rand].mean() > 0.6:
                maske[ys, xs] = True
    return maske


# ---------------------------------------------------------------------------------------------------- HD maps
def dehnen(m: np.ndarray, r: int) -> np.ndarray:
    out = m.copy()
    for _ in range(r):
        n = out.copy()
        n[1:] |= out[:-1]
        n[:-1] |= out[1:]
        n[:, 1:] |= out[:, :-1]
        n[:, :-1] |= out[:, 1:]
        out = n
    return out


def maske_hd(maske_o: np.ndarray, orig_alpha: np.ndarray, hd_alpha: np.ndarray, faktor: int, rand_hd: int) -> np.ndarray:
    """Ground mask at HD resolution (bool): original nearest × faktor, plus the margin of the HD graphic outside the
    original silhouette up to `rand_hd` original pixels around the mask, intersected with the HD alpha."""
    m = maske_o.repeat(faktor, 0).repeat(faktor, 1)
    aussen = ~(orig_alpha > 0).repeat(faktor, 0).repeat(faktor, 1)
    m = m | (dehnen(m, rand_hd * faktor) & aussen)
    return m & (hd_alpha > 0)


def maske_polygon_hd(bereich: list, hd_alpha: np.ndarray, faktor: int) -> np.ndarray:
    """Ground mask at HD resolution (bool) directly from the polygon in original pixels, intersected with the HD
    alpha."""
    H, W = hd_alpha.shape
    poly = Image.new("L", (W, H), 0)
    ImageDraw.Draw(poly).polygon([(x * faktor, y * faktor) for x, y in bereich], fill=1)
    return np.asarray(poly, bool) & (hd_alpha > 0)


def hoehe_spalten(objekt: np.ndarray, faktor: int) -> np.ndarray:
    """Height in world pixels per HD pixel: distance to the next non-object pixel below (ground or transparent),
    measured to the bottom edge of the pixel; 0 outside objects."""
    H, W = objekt.shape
    h = np.zeros((H, W), np.float64)
    lauf = np.zeros(W, np.float64)
    for y in range(H - 1, -1, -1):
        lauf = np.where(objekt[y], lauf + 1.0, 0.0)
        h[y] = lauf
    return h / faktor


def halbieren(werte: np.ndarray, maske: np.ndarray, leer=0.0) -> np.ndarray:
    """Mean per 2×2 block over the pixels of the mask, value only. Computed step by step in the same summation order as
    the G-buffer downsampling, otherwise edge values flip when rounding."""
    w = np.asarray(werte, np.float64)[..., None]
    m = np.asarray(maske, bool)
    H, W = m.shape
    ph, pw = H + H % 2, W + W % 2
    wp = np.zeros((ph, pw, 1))
    mp = np.zeros((ph, pw))
    wp[:H, :W] = w
    mp[:H, :W] = m
    s = (wp * mp[..., None]).reshape(ph // 2, 2, pw // 2, 2, -1).sum((1, 3))
    k = mp.reshape(ph // 2, 2, pw // 2, 2).sum((1, 3))
    return np.where(k[..., None] > 0, s / np.maximum(k, 1)[..., None], leer)[..., 0]


def hoehe_kodieren(h: np.ndarray) -> np.ndarray:
    return np.clip(np.round(np.asarray(h, np.float64) / HOEHE_SCHRITT), 0, 255).astype(np.uint8)


def karten(maske_o: np.ndarray, orig_alpha: np.ndarray, hd_rgba: np.ndarray, faktor: int, rand_hd: int,
           boden: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray]:
    """Return (bodenmaske, hoehe) at half resolution as uint8 according to the G-buffer contract (field bodenmaske).
    boden: precomputed HD mask (bool), otherwise `maske_hd`."""
    alpha = hd_rgba[..., 3]
    if boden is None:
        boden = maske_hd(maske_o, orig_alpha, alpha, faktor, rand_hd)
    silhouette = alpha >= 128
    objekt = (alpha > 0) & ~boden
    hoehe = hoehe_spalten(objekt, faktor)
    h_halb = halbieren(np.where(boden, 0.0, hoehe), silhouette | boden)
    # The mean only covers opaque pixels: at the frayed edge towards the surroundings, a block with one ground pixel
    # and otherwise transparent pixels is ground; otherwise it would cast a contact shadow in front of the yard as an
    # object.
    b_halb = halbieren(boden.astype(np.float64), alpha > 0)
    return np.where(b_halb >= 0.5, 255, 0).astype(np.uint8), hoehe_kodieren(h_halb)


def abstand(quelle: np.ndarray, r_max: int) -> np.ndarray:
    """Distance in pixels (alternating 4- and 8-neighbour steps, octagonal) to the nearest source, capped at r_max."""
    d = np.full(quelle.shape, float(r_max), np.float64)
    d[quelle] = 0.0
    erreicht = quelle.copy()
    for r in range(1, r_max):
        n = erreicht.copy()
        n[1:] |= erreicht[:-1]
        n[:-1] |= erreicht[1:]
        n[:, 1:] |= erreicht[:, :-1]
        n[:, :-1] |= erreicht[:, 1:]
        if r % 2 == 0:
            n[1:, 1:] |= erreicht[:-1, :-1]
            n[1:, :-1] |= erreicht[:-1, 1:]
            n[:-1, 1:] |= erreicht[1:, :-1]
            n[:-1, :-1] |= erreicht[1:, 1:]
        d[n & ~erreicht] = r
        erreicht = n
    return d


def glaetten(a: np.ndarray, sigma: float) -> np.ndarray:
    """Gaussian filter (separable, edge pixels repeated)."""
    if sigma <= 0:
        return a.astype(np.float64)
    r = max(1, int(np.ceil(2.5 * sigma)))
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2)
    k /= k.sum()
    out = a.astype(np.float64)
    for achse in (0, 1):
        pd = np.pad(out, [(r, r) if i == achse else (0, 0) for i in range(2)], mode="edge")
        n = out.shape[achse]
        out = sum(w * np.take(pd, np.arange(i, i + n), axis=achse) for i, w in enumerate(k))
    return out


def gewicht_ganz(boden: np.ndarray, alpha: np.ndarray, faktor: int, spec: dict) -> np.ndarray:
    """Mode `ganz`: full inside the ground, fading softly over `breite` original pixels towards walls (opaque, not
    ground)."""
    breite = max(1, round(spec.get("breite", 1) * faktor))
    return np.clip(abstand((alpha > 0) & ~boden, breite + 1) / breite, 0.0, 1.0)


def bodenfarbe(boden: np.ndarray, hd_rgba: np.ndarray, faktor: int, spec: dict, bf: dict) -> np.ndarray:
    """Field bodenfarbe (H/2 × W/2 × 2, uint8 L, A) from the HD ground mask (bool, HD resolution) according to spec
    (modus ganz|rand, breite in original pixels); bf: parameters `bodenfarbe` (sigma, staerke, helligkeit)."""
    alpha = hd_rgba[..., 3]
    breite = max(1, round(spec.get("breite", 1) * faktor))
    if spec["modus"] == "ganz":
        w = gewicht_ganz(boden, alpha, faktor, spec)
    elif spec["modus"] == "rand":
        # fade inwards from the edge towards the surroundings (transparent or image border)
        aussen = np.pad(alpha == 0, 1, constant_values=True)
        d = abstand(aussen, breite + 2)[1:-1, 1:-1]
        w = np.clip(1.0 - (d - 1.0) / breite, 0.0, 1.0)
    else:
        raise ValueError(f"bodenfarbe: modus {spec['modus']!r} unbekannt (ganz|rand)")
    w = np.where(boden, w * float(spec.get("anteil", 1.0)), 0.0)
    rgb = hd_rgba[..., :3].astype(np.float64)
    lum = rgb @ np.array([0.299, 0.587, 0.114])
    gewicht = boden * (alpha / 255.0)
    mittel = float((lum * gewicht).sum() / max(gewicht.sum(), 1e-6))
    sigma = bf["sigma"] * faktor
    lum_s = glaetten(lum * gewicht, sigma) / np.maximum(glaetten(gewicht, sigma), 1e-6)
    k = bf["helligkeit"] * (1.0 + spec.get("staerke", bf["staerke"]) * (lum_s / max(mittel, 1.0) - 1.0))
    L = np.where(boden, np.clip(np.round(128.0 * k), 0, 255), 128.0)
    H, W = boden.shape
    halb = np.zeros(((H + 1) // 2, (W + 1) // 2, 2), np.float64)
    for kanal, v in enumerate((L, w * 255.0)):
        pd = np.pad(v, ((0, H % 2), (0, W % 2)), mode="edge")
        halb[..., kanal] = pd.reshape(halb.shape[0], 2, halb.shape[1], 2).mean(axis=(1, 3))
    return np.clip(np.round(halb), 0, 255).astype(np.uint8)


# ------------------------------------------------------------------------------------------------- Winter buildings
def winter_vorlage(o_sommer: np.ndarray, sommer: dict, winter: dict) -> tuple[np.ndarray, tuple[int, int]]:
    """Original used for the mask of a winter building.

    The winter HD image is the summer HD image with snow, placed origin on origin onto the canvas of the winter
    original (kern_rfr/winter.gebaeude). Yard and base are therefore where they are in summer, not where the winter
    original draws them, so the mask is computed from the summer original on the same canvas.
    sommer, winter: targets with nx, ny (origin) and groesse. Returns (RGBA, offset (dx, dy))."""
    from kern_rfr import winter as winterkern
    so, wo = (int(sommer["nx"]), int(sommer["ny"])), (int(winter["nx"]), int(winter["ny"]))
    gr = (int(winter["groesse"][0]), int(winter["groesse"][1]))
    return winterkern.ausrichten(o_sommer, so, wo, gr), (wo[0] - so[0], wo[1] - so[1])


def spec_winter(spec: dict, versatz: tuple[int, int]) -> dict:
    """Summer spec for the winter building: polygon shifted by the canvas offset, without `bodenfarbe` (the winter
    method paints the base with snow itself, so the ground colour would not be verified)."""
    s = {k: v for k, v in spec.items() if k != "bodenfarbe"}
    if s.get("bereich"):
        s["bereich"] = [(x + versatz[0], y + versatz[1]) for x, y in s["bereich"]]
    return s


# ------------------------------------------------------------------------------------------ Sand base in winter
def _korn(H: int, W: int) -> np.ndarray:
    """Fine noise (mean 0, spread about 1) from an integer hash of the pixel position, identical on every platform."""
    y, x = np.mgrid[0:H, 0:W].astype(np.uint32)
    h = (x * np.uint32(73856093)) ^ (y * np.uint32(19349663))
    h ^= h >> np.uint32(13)
    h *= np.uint32(0x5BD1E995)
    h ^= h >> np.uint32(15)
    u = (h & np.uint32(0xFFFF)).astype(np.float64) / 65535.0
    k = glaetten(u - 0.5, 0.7)
    return k / max(float(k.std()), 1e-6)


def _sand_fuellen(ziel: np.ndarray, quelle: np.ndarray, farbe: np.ndarray, spec: dict) -> np.ndarray:
    """Colour for the pixels `ziel` from the sand `quelle` (bool): the smoothed colour of the nearby sand (normalised
    convolution with the smallest radius from `fuell_weiten` HD pixels that covers enough sand) plus a grain with the
    spread of the sand (`_korn`). Sand patches are not copied, as copies showed seams and repeated painted shadows."""
    q = quelle.astype(np.float64)
    out = farbe.copy()
    offen = ziel.copy()
    lum = farbe @ np.array([0.299, 0.587, 0.114])
    glatt_lum = glaetten(lum * q, 2.0) / np.maximum(glaetten(q, 2.0), 1e-6)
    streuung = float(np.std((lum - glatt_lum)[quelle])) if quelle.any() else 0.0
    korn = _korn(*ziel.shape) * streuung * spec.get("korn", 0.5)
    for sigma in spec.get("fuell_weiten", (8, 16, 32, 64)):
        w = glaetten(q, sigma)
        c = np.stack([glaetten(farbe[..., k] * q, sigma) for k in range(3)], axis=-1) / np.maximum(w, 1e-6)[..., None]
        neu = offen & (w > 0.05)
        out[neu] = c[neu] * (1.0 + korn[neu] / np.maximum(c[neu] @ np.array([0.299, 0.587, 0.114]), 1.0))[:, None]
        offen &= ~neu
    if offen.any() and quelle.any():  # far from any sand (cactus at the edge of the summer canvas): median of the sand
        m = np.median(farbe[quelle], axis=0)
        out[offen] = m * (1.0 + korn[offen] / max(float(m @ np.array([0.299, 0.587, 0.114])), 1.0))[:, None]
    return out


def _flach(farbe: np.ndarray, gewicht: np.ndarray, sigma: float) -> np.ndarray:
    """Remove large-scale brightness variation from the sand (painted shadows of the summer walls, dark contact zones)
    while keeping the grain: colour × mean / smoothed brightness (normalised convolution over the sand pixels
    `gewicht`)."""
    lum = farbe @ np.array([0.299, 0.587, 0.114])
    glatt = glaetten(lum * gewicht, sigma) / np.maximum(glaetten(gewicht, sigma), 1e-6)
    mittel = float(np.median(lum[gewicht > 0.5])) if (gewicht > 0.5).any() else 128.0
    return farbe * (mittel / np.maximum(glatt, 1.0))[..., None]


def _sandfarben(farbe: np.ndarray, sand: np.ndarray, spec: dict) -> np.ndarray:
    """Pixels in the colour of the sand `sand`: brightness between `dunkel` and `hell` × median, hue (red and green
    share of the sum) at most `farbton` away from the median."""
    lum = farbe @ np.array([0.299, 0.587, 0.114])
    m = float(np.median(lum[sand]))
    summe = np.maximum(farbe.sum(axis=-1), 1.0)
    ton = farbe[..., :2] / summe[..., None]
    abweichung = np.linalg.norm(ton - np.median(ton[sand], axis=0), axis=-1)
    return (lum >= spec.get("dunkel", 0.8) * m) & (lum <= spec.get("hell", 1.2) * m) \
        & (abweichung <= spec.get("farbton", 0.03))


def sockel_winter(s_rgba: np.ndarray, s_boden: np.ndarray, s_maske_o: np.ndarray, s_alpha_o: np.ndarray,
                  so: tuple[int, int], w_rgba: np.ndarray, w_boden: np.ndarray, wo: tuple[int, int], faktor: int,
                  spec: dict) -> dict:
    """Sand base of a winter building as a ground spot.

    The winter original does not draw the sand under buildings that have it in summer, and the winter canvas is
    smaller than the summer one. Without this spot the sand would disappear once the building is finished.

    The spot is the sand of the summer HD image (HD ground mask `s_boden`), placed origin on origin over the winter
    canvas and extending `rand` original pixels beyond its edge, with large-scale brightness flattened (`_flach`:
    removes the painted shadows of the summer walls). Only sand in sand colour is used as a source (`_sandfarben`:
    brightness `dunkel` to `hell` × median, hue up to `farbton`, small islands removed by `oeffnen` original pixels);
    cacti, wall remains of the wider summer canvas, the foot of the summer walls and sand close to them
    (`wand_abstand`) are filled with nearby sand (`_sand_fuellen`). In the original, the area per column is everything
    opaque from `fuss` pixels above the topmost ground pixel `s_maske_o` (`s_alpha_o`: alpha). Inside the winter canvas
    the sand of the winter image itself is used, blended into the summer sand over `uebergang` original pixels towards
    its edge; the summer sand colour is pulled towards the median of the winter sand. The body is the winter image
    without its sand in this transition; under its opaque pixels the spot is empty. so/wo: origins (nx, ny) in
    original pixels.
    Returns {"bodenfleck": RGBA, "koerper": RGBA, "rand": int}; {} without summer sand (no spot)."""
    f = int(faktor)
    boden_o = np.asarray(s_maske_o, bool)
    if not boden_o.any():
        return {}
    # ground under the building in the original: per column, everything opaque from `fuss` pixels above the topmost
    # sand pixel downwards (cacti in front of the sand, foot of the walls), only inside the silhouette
    fuss = int(spec.get("fuss", 3))
    zeilen = np.arange(boden_o.shape[0])[:, None]
    oben = np.where(boden_o.any(axis=0), np.argmax(boden_o, axis=0), boden_o.shape[0])
    # columns where a cactus hides the sand completely take the top edge of their neighbours
    nachbar = int(spec.get("nachbar", 4))
    oben = np.min([np.roll(np.pad(oben, nachbar, mode="edge"), k)[nachbar:-nachbar] for k in range(-nachbar, nachbar + 1)],
                  axis=0)
    voll_o = (zeilen >= oben[None, :] - fuss) & (np.asarray(s_alpha_o) > 0)
    deckt = s_rgba[..., 3] > 0
    voll_hd = voll_o.repeat(f, 0).repeat(f, 1)[:deckt.shape[0], :deckt.shape[1]] & deckt
    a_s = np.where(s_boden, s_rgba[..., 3] / 255.0, 0.0)
    a_s = np.maximum(a_s, voll_hd)
    # sand is a source only away from summer walls and cacti (their foot has a dark contact line that would be exposed
    # in front of the differently placed winter walls); everything else in the spot is filled with sand
    nah = dehnen(deckt & ~s_boden, int(spec.get("wand_abstand", 2)) * f)
    Hw, Ww = w_rgba.shape[:2]
    # summer in HD pixels of the winter canvas: x_w = x_s + (wo − so) · f
    ox, oy = (wo[0] - so[0]) * f, (wo[1] - so[1]) * f
    ys, xs = np.nonzero(a_s)
    ueber = max(0, -(xs.min() + ox), -(ys.min() + oy), xs.max() + ox + 1 - Ww, ys.max() + oy + 1 - Hw)
    rand = -(-int(ueber) // f)
    R = rand * f
    H, W = Hw + 2 * R, Ww + 2 * R

    def auf_leinwand(a: np.ndarray, x0: int, y0: int) -> np.ndarray:
        out = np.zeros((H, W) + a.shape[2:], a.dtype)
        h, w = a.shape[:2]
        qx, qy, zx, zy = max(0, -x0), max(0, -y0), max(0, x0), max(0, y0)
        bw, bh = min(w - qx, W - zx), min(h - qy, H - zy)
        if bw > 0 and bh > 0:
            out[zy:zy + bh, zx:zx + bw] = a[qy:qy + bh, qx:qx + bw]
        return out

    sx0, sy0 = ox + R, oy + R
    s_a, s_c = auf_leinwand(a_s, sx0, sy0), auf_leinwand(s_rgba[..., :3].astype(np.float64), sx0, sy0)
    sand = auf_leinwand(s_boden & (s_rgba[..., 3] == 255) & ~nah, sx0, sy0)
    if sand.any():
        s_c = _flach(s_c, sand.astype(np.float64), spec.get("flach", 3) * f)
        # only sand in sand colour is a source: dark lines (edges of painted steps), bright spots, cacti and wall
        # remains of the summer canvas are filled with sand; small islands (pebbles, painted marks) drop out via `oeffnen`
        sand &= _sandfarben(s_c, sand, spec)
        r_off = int(spec.get("oeffnen", 1)) * f // 2
        if r_off > 0:
            sand &= dehnen(~dehnen(~sand, r_off), r_off)
    a_w = np.where(w_boden, w_rgba[..., 3] / 255.0, 0.0)
    w_a, w_c = auf_leinwand(a_w, R, R), auf_leinwand(w_rgba[..., :3].astype(np.float64), R, R)
    if sand.any():
        # (also under the winter sand: the spot shows summer sand there, see below)
        luecken = (auf_leinwand((voll_hd | s_boden) & deckt, sx0, sy0) | (w_a > 0)) & ~sand
        s_c = _sand_fuellen(luecken, sand, s_c, spec)
    # pull the summer sand colour towards the median of the winter sand (only with enough winter sand, capped)
    voll_s, voll_w = s_a > 0.9, w_a > 0.9
    if voll_w.sum() >= spec.get("farbe_min_px", 200) * f * f // 16 and voll_s.any():
        g = np.median(w_c[voll_w], axis=0) / np.maximum(np.median(s_c[voll_s], axis=0), 1.0)
        kappe = spec.get("farbe_kappe", 0.3)
        s_c = s_c * np.clip(g, 1.0 - kappe, 1.0 + kappe)
    # weight of the winter sand: 1 inside, falling to 0 over `uebergang` towards the edge of the winter canvas (where
    # its sand is cut off)
    yy, xx = np.mgrid[0:H, 0:W]
    innen = np.minimum(np.minimum(xx - R, Ww - 1 - (xx - R)), np.minimum(yy - R, Hw - 1 - (yy - R))) + 0.5
    rampe = np.clip(innen / max(spec.get("uebergang", 3) * f, 1), 0.0, 1.0)
    # winter sand over summer sand, weighted by the ramp; its semi-transparent fringe (bright image edge) counts only
    # where there is no summer sand
    t = np.where(s_a > 0, rampe * (w_a >= 1.0), 1.0) * w_a
    alpha = 1.0 - (1.0 - t) * (1.0 - s_a)
    # body: the sand of the winter image stays only where the spot shows it too (opaque, inside); fringe and transition
    # are shown by the spot
    behalten = rampe[R:R + Hw, R:R + Ww] * (w_rgba[..., 3] == 255)
    koerper = w_rgba.copy()
    koerper[..., 3] = np.round(w_rgba[..., 3] * np.where(w_boden, behalten, 1.0)).astype(np.uint8)
    koerper[koerper[..., 3] == 0] = 0
    # Under the opaque body the spot is empty rather than repeating the body's pixels: where the image matches the
    # ground below, the shadow pass treats it as ground (CastShadow.composite isGround), and the shadow of the flag on
    # the roof would then fall on the wall.
    alpha = np.where(auf_leinwand(koerper[..., 3] == 255, R, R), 0.0, alpha)
    farbe = (t[..., None] * w_c + ((1.0 - t) * s_a)[..., None] * s_c) / np.maximum(alpha, 1e-6)[..., None]
    fleck = np.zeros((H, W, 4), np.uint8)
    fleck[..., :3] = np.clip(np.round(farbe), 0, 255).astype(np.uint8)
    fleck[..., 3] = np.clip(np.round(alpha * 255.0), 0, 255).astype(np.uint8)
    fleck[fleck[..., 3] == 0] = 0
    return {"bodenfleck": fleck, "koerper": koerper, "rand": rand}


def sockel_grafik(o_sommer: np.ndarray, s_rgba: np.ndarray, s_spec: dict, sommer: dict, o_winter: np.ndarray,
                  w_rgba: np.ndarray, w_spec: dict, winter: dict, faktor: int, p: dict,
                  palette: np.ndarray | None) -> dict:
    """Fields of the sand base of a winter building (`sockel_winter` in its spec): masks of summer (o_sommer: summer
    original, s_rgba: summer HD image of the package) and winter (o_winter: summer original on the winter canvas,
    winter_vorlage) as in `grafik`, then `sockel_winter`. sommer/winter: targets with nx, ny.
    Returns {"bodenfleck", "koerper", "rand"} or {} without a base."""
    m_s, bh_s = masken(o_sommer, s_rgba, faktor, s_spec, p, palette)
    _, bh_w = masken(o_winter, w_rgba, faktor, w_spec, p, palette)
    return sockel_winter(s_rgba, bh_s, m_s, o_sommer[..., 3], (int(sommer["nx"]), int(sommer["ny"])), w_rgba, bh_w,
                         (int(winter["nx"]), int(winter["ny"])), faktor, w_spec["sockel_winter"])


# ------------------------------------------------------------------------------------------------------ Per graphic
def spec_fuer(p: dict, ort: str) -> dict | None:
    """Spec of the graphic "archiv/index" from the parameters, overlaid with `uhd_anpassung` in profile uhd; None if it
    gets no mask (not in sprites, or listed under `ausser`)."""
    s = (p.get("sprites") or {}).get(ort)
    if s is None or ort in (p.get("ausser") or []):
        return None
    if p.get("profil") == "uhd":
        s = {**s, **(p.get("uhd_anpassung") or {}).get(ort, {})}
    return s


def masken(orig_rgba: np.ndarray, hd_rgba: np.ndarray, faktor: int, spec: dict, p: dict,
           palette: np.ndarray | None) -> tuple[np.ndarray, np.ndarray]:
    """Return (ground pixels of the original, HD ground mask), both bool."""
    if hd_rgba.shape[:2] != (orig_rgba.shape[0] * faktor, orig_rgba.shape[1] * faktor):
        raise ValueError(texte.m("bm.groesse"))
    m = maske_original(orig_rgba, spec, palette, p)
    bh = maske_polygon_hd(spec["bereich"], hd_rgba[..., 3], faktor) if spec.get("polygon_hd") \
        else maske_hd(m, orig_rgba[..., 3], hd_rgba[..., 3], faktor, p["rand_hd"])
    return m, bh


def grafik(orig_rgba: np.ndarray, hd_rgba: np.ndarray, faktor: int, spec: dict, p: dict,
           palette: np.ndarray | None) -> dict[str, np.ndarray]:
    """Fields of one graphic: {bodenmaske, hoehe[, bodenfarbe]} as uint8 arrays (without `ohne_saum`)."""
    m, bh = masken(orig_rgba, hd_rgba, faktor, spec, p, palette)
    boden, hoehe = karten(m, orig_rgba[..., 3], hd_rgba, faktor, p["rand_hd"], boden=bh)
    out = {"bodenmaske": boden, "hoehe": hoehe}
    if spec.get("bodenfarbe"):
        out["bodenfarbe"] = bodenfarbe(bh, hd_rgba, faktor, spec["bodenfarbe"], p["bodenfarbe"])
    return out


def block_pruefen(b: dict | None) -> str | None:
    """Return the reason why the setup cannot compute this block, or None (without masks the package works as is)."""
    if not b:
        return texte.m("bm.block")
    if b.get("verfahren") != VERFAHREN or b.get("fassung") != FASSUNG:
        return texte.m("bm.verfahren", v=b.get("verfahren"), f=b.get("fassung"), kv=VERFAHREN, kf=FASSUNG)
    if (b.get("parameter") or {}).get("ohne_saum"):
        return texte.m("bm.saum")
    return None


def anwenden(b: dict, hd_dir: Path, d: dict, original, palette: np.ndarray | None) -> dict:
    """Attach the masks of block `b` to the entries of `d` (hd.json in `hd_dir`): per target load the image, get the
    original via `original(ziel)` (RGBA array or None), compute, write the fields to `bilder/<stamm>.<feld>.png` and
    add the paths (and `fuss_ohne_boden`) to the entry. `d` is modified in place; the caller writes it.
    Returns the report {gesamt, ok, gleich_soll, eigenes_bild, ohne: [{id, grund}], kopf}."""
    grund = block_pruefen(b)
    if grund:
        return {"gesamt": 0, "ok": 0, "gleich_soll": 0, "eigenes_bild": 0, "ohne": [], "grund": grund}
    p = b["parameter"]
    nach_ort = {f"{e.get('archiv')}/{e.get('index')}": e for e in d["eintraege"]}
    ber = {"gesamt": len(b["ziele"]), "ok": 0, "gleich_soll": 0, "eigenes_bild": 0, "ohne": []}
    kennzahlen = {}
    for z in b["ziele"]:
        sommer = z.get("sommer")   # winter building: mask from the summer graphic (winter_vorlage)
        e, spec = nach_ort.get(z["id"]), spec_fuer(p, sommer["id"] if sommer else z["id"])
        try:
            if e is None:
                raise LookupError(texte.m("bm.eintrag"))
            if spec is None:
                raise LookupError(texte.m("bm.parameter"))
            o = original(sommer["ziel"] if sommer else z["ziel"])
            if o is None:
                raise LookupError(texte.m("bm.original"))
            if sommer:
                o, versatz = winter_vorlage(o, sommer["ziel"], z["ziel"])
                spec = spec_winter(spec, versatz)
            with Image.open(hd_dir / e["ebenen"]["bild"]) as im:
                hd_rgba = np.asarray(im.convert("RGBA"))
            faktor = int(e.get("faktor", z["faktor"]))
            felder = grafik(o, hd_rgba, faktor, spec, p, palette)
            if sommer and spec.get("sockel_winter"):
                felder.update(_sockel_anwenden(sommer, z, nach_ort, hd_dir, o, hd_rgba, spec, faktor, p, palette,
                                               original))
        except (LookupError, OSError, ValueError, KeyError) as f:
            ber["ohne"].append({"id": z["id"], "grund": str(f)[:200]})
            continue
        stamm = Path(e["ebenen"]["bild"]).stem
        gleich = True
        rand = felder.pop("rand", None)
        if rand is not None:
            e["bodenfleck_rand"] = rand
        for feld, arr in felder.items():
            rel = f"bilder/{stamm}.{feld}.png"
            ziel = hd_dir / rel
            ziel.unlink(missing_ok=True)   # never write into a hard link of the base
            Image.fromarray(arr, FELDER[feld]).save(ziel)
            e[feld] = rel
            gleich &= pixel_sha(arr) == (z.get("soll") or {}).get(feld)
        if z.get("fuss_ohne_boden"):
            e["fuss_ohne_boden"] = True
        eigen = pixel_sha(hd_rgba) != (z.get("quelle") or {}).get("bild")
        ber["ok"] += 1
        ber["gleich_soll"] += gleich
        ber["eigenes_bild"] += eigen
        kennzahlen[z["id"]] = {"gleich_soll": gleich, **({"eigenes_bild": True} if eigen else {})}
    d["bodenmaske"] = {"fassung": b["fassung"], "verfahren": b["verfahren"], "parameter": p, "kennzahlen": kennzahlen}
    return ber


def _sockel_anwenden(sommer: dict, z: dict, nach_ort: dict, hd_dir: Path, o_winter: np.ndarray, w_rgba: np.ndarray,
                     w_spec: dict, faktor: int, p: dict, palette: np.ndarray | None, original) -> dict:
    """Sand base (`sockel_grafik`) for the winter target z: fetch the package's summer entry and summer original. If
    either is missing, the winter building gets no base."""
    s_e, s_spec = nach_ort.get(sommer["id"]), spec_fuer(p, sommer["id"])
    o_sommer = original(sommer["ziel"])
    if s_e is None or s_spec is None or o_sommer is None:
        return {}
    with Image.open(hd_dir / s_e["ebenen"]["bild"]) as im:
        s_rgba = np.asarray(im.convert("RGBA"))
    return sockel_grafik(o_sommer, s_rgba, s_spec, sommer["ziel"], o_winter, w_rgba, w_spec, z["ziel"], faktor, p,
                         palette)


def rezept_laden(ordner: Path) -> dict | None:
    """Return block `bodenmaske` of the recipe in `ordner`, None without that block."""
    import json
    from kern_rfr import sommerbau
    idx = Path(ordner) / "index.json"
    if not idx.is_file():
        return None
    t = (json.loads(idx.read_text(encoding="utf-8")).get("teile") or {}).get("bodenmaske")
    return sommerbau.teil_laden(Path(ordner), t) if t else None


def original_aus(orig: dict):
    """Access to the originals of the summer block (`sommerbau.originale_lesen`: (file, archive, index) -> original)
    for `anwenden`: returns RGBA only if the target's pixel checksum matches."""
    def holen(ziel: dict):
        o = orig.get((ziel.get("datei_original"), ziel.get("archiv"), ziel.get("index")))
        return o.rgba if o is not None and o.sha == ziel.get("pixel_sha256") else None
    return holen
