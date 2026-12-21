"""Split a construction site icon into its body and its floating shadow (recipe stage `ohneschatten`).

Takes an HD image of the golden construction aid icons (map graphics map_*_z/50–55) and separates the body without
the black shadow below it from the shadow shape alone. The game draws `bodenfleck` translucently on the ground and
`koerper` floating and pulsing above it. No model, no GPU, no coordinates: the same input yields the same pixels.

Method (on the grid original × f; the HD image is already aligned to it):
1. Original: black (RGB 0; palette indices 0, 147 and 252, hence matched by colour) is outline, door, window and
   shadow at once. Body K = opaque non-black pixels, plus black gaps in a row of at most `luecke` pixels that are at
   least two rows high (doors, windows), plus enclosed holes. Shadow S = black pixels not touching K (8-neighbourhood;
   the outline is the ring around K).
2. Zone (`_zone`, analysis grid of `analyse` pixels per original pixel): dark achromatic regions of the HD image
   (luma < `dunkel_l`, |R − B| < `dunkel_c`) that survive an opening of `dick` original pixels (thin outlines drop out)
   and connect to such a region near S (`naehe` original pixels, never seeded from a window), dilated by `rand`
   original pixels. Doors and windows (`tuer_teile`: at most `luecke` wide, compact, dark in the HD image) are excluded,
   bounded below by the bottom edge of the wall (`_tueren`). The HD shadow may thus differ from the original's, while
   outlines away from the shadow are kept.
3. Inside the zone, pixels with luma ≥ `l_rein` and R − B ≥ `rb_rein` are pure (gold, orange, brown). The colour of
   pure pixels is propagated `saum`·f pixels into the zone. A zone pixel is treated as a mix of that colour and an
   achromatic shadow: fraction a = (R − B − c0)/(R − B of the pure colour − c0), smoothed with `glatt`; from 0.5 on it
   belongs to the body (only if connected to the body outside the zone), with a soft edge of width `kante`
   (nachbearbeitung.KANTE_AA). Body pixels in the zone get the pure colour (no black fringe). Fragments not connected
   to the pure body are dropped.
4. bodenfleck: alpha = removed fraction of the HD image, RGB 0, no opacity baked in; extended upwards under the body
   by `unter_koerper` original pixels (within its silhouette only), then blurred outwards with a Gaussian of `weich`
   original pixels (the interior keeps full coverage). With `grundriss` "iso" (building icons) the shadow area hidden
   under the body is completed to the full footprint (`grundriss_iso`); "keiner" (flag, mine) keeps the silhouette of
   the visible shadow. With "polygon" the polygons in `polygone` (original pixels, fitted from vector drawings) replace
   the measured spot entirely (`polygon_deckung`), smoothed symmetrically with `weich`; the body stays as in 2.–3.

Parameters and pixel checksums (`soll`) are stored per entry under `stufen` in the provenance recipe.

  maske(o)                          (K, S) bool on the grid of the original.
  trennen(o, hd, parameter)         (koerper RGBA, bodenfleck RGBA, info) on the grid of hd.
  messen(o, hd, koerper, bodenfleck) metrics rest, saum, tuer, erhalten, fleck.
"""
import hashlib

import numpy as np
from PIL import Image

from kern_rfr import nachbearbeitung as nb

VERFAHREN = "ohneschatten"
FASSUNG = 4   # 2: no extension under the body, softer outer edge; 3: footprint;
#             4: shadow shape from vector polygons
PARAMETER = {"schatten_rgb": [0, 0, 0], "luecke": 3, "analyse": 12, "dunkel_l": 60.0, "dunkel_c": 25.0, "dick": 0.2, "naehe": 5,
             "rand": 0.3, "l_rein": 45.0, "rb_rein": 30.0, "saum": 0.25, "glatt": 1.5, "kante": nb.KANTE_AA, "unter_koerper": 0.0,
             "weich": 0.75, "grundriss": "keiner", "steigung": 0.5, "polygone": []}
GRUNDRISSE = ("keiner", "iso", "polygon")
UEBERABTASTUNG = 4   # sample points per HD pixel and axis when rasterising the polygons
C0_MAX = 20.0


class OhneschattenFehler(ValueError):
    pass


def pixel_sha256(a: np.ndarray) -> str:
    """Size plus raw bytes, as in kern_rfr/ohneboden.pixel_sha256."""
    return hashlib.sha256(f"{a.shape[1]}x{a.shape[0]}:".encode() + np.ascontiguousarray(a).tobytes()).hexdigest()


def parameter(p: dict | None = None) -> dict:
    """Return the parameters of the current version completed with defaults; unknown names raise (recipe typos)."""
    p = dict(p or {})
    fremd = set(p) - set(PARAMETER)
    if fremd:
        raise OhneschattenFehler(f"unbekannte Parameter {sorted(fremd)}")
    return {**PARAMETER, **p}


def _weiten8(m: np.ndarray, n: int = 1) -> np.ndarray:
    """Square dilation by n pixels (8-neighbourhood), no continuation beyond the border."""
    for _ in range(int(n)):
        p = np.pad(m, 1)
        h, w = m.shape
        m = np.zeros_like(m)
        for dy in range(3):
            for dx in range(3):
                m = m | p[dy:dy + h, dx:dx + w]
    return m


def _loecher(k: np.ndarray) -> np.ndarray:
    """Pixels outside k that cannot be reached from the image border through non-k pixels (4-neighbourhood)."""
    h, w = k.shape
    aussen = np.zeros_like(k)
    stapel = [(y, x) for y in range(h) for x in (0, w - 1)] + [(y, x) for x in range(w) for y in (0, h - 1)]
    while stapel:
        y, x = stapel.pop()
        if 0 <= y < h and 0 <= x < w and not k[y, x] and not aussen[y, x]:
            aussen[y, x] = True
            stapel += [(y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)]
    return ~k & ~aussen


def maske(o: np.ndarray, p: dict | None = None) -> tuple[np.ndarray, np.ndarray]:
    """Split an original RGBA (H×W×4) into (body K, shadow S), bool H×W (step 1)."""
    p = parameter(p)
    o = np.asarray(o, np.uint8)
    deckend = o[..., 3] > 0
    schwarz = deckend & (o[..., :3] == np.asarray(p["schatten_rgb"], np.uint8)).all(-1)
    k = deckend & ~schwarz
    if not k.any():
        raise OhneschattenFehler("Original ohne Körper (nur Schwarz)")
    luecke = int(p["luecke"])
    lu = np.zeros_like(k)
    for y in range(k.shape[0]):
        xs = np.flatnonzero(k[y])
        for a, b in zip(xs[:-1], xs[1:]):
            if 1 < b - a <= luecke + 1 and schwarz[y, a + 1:b].all():
                lu[y, a + 1:b] = True
    loch = _loecher(k) & schwarz
    tl = lu | loch                       # doors and windows are at least two rows high, a row of outline is not
    zwei = np.zeros_like(lu)
    zwei[1:] |= tl[:-1]
    zwei[:-1] |= tl[1:]
    gefuellt = k | (lu & zwei) | loch
    s = schwarz & ~_weiten8(gefuellt, 1)
    return gefuellt, s


def _hoch(m: np.ndarray, f: int) -> np.ndarray:
    return np.repeat(np.repeat(m, f, axis=0), f, axis=1)


def _luma(rgb: np.ndarray) -> np.ndarray:
    return rgb[..., 0] * 0.299 + rgb[..., 1] * 0.587 + rgb[..., 2] * 0.114


def _tragen(farbe: np.ndarray, bekannt: np.ndarray, schritte: int) -> tuple[np.ndarray, np.ndarray]:
    """Propagate the colour of known pixels step by step into their neighbourhood (mean of known 3×3 neighbours).
    Returns (colour, known). Known pixels keep their colour."""
    farbe = np.where(bekannt[..., None], farbe, 0.0)
    gew = bekannt.astype(np.float64)
    h, w = bekannt.shape
    for _ in range(int(schritte)):
        pf, pg = np.pad(farbe * gew[..., None], ((1, 1), (1, 1), (0, 0))), np.pad(gew, 1)
        sf, sg = np.zeros_like(farbe), np.zeros_like(gew)
        for dy in range(3):
            for dx in range(3):
                sf += pf[dy:dy + h, dx:dx + w]
                sg += pg[dy:dy + h, dx:dx + w]
        neu = (gew == 0) & (sg > 0)
        if not neu.any():
            break
        farbe = np.where(neu[..., None], sf / np.maximum(sg, 1e-9)[..., None], farbe)
        gew = np.where(neu, 1.0, gew)
    return farbe, gew > 0


def _nach_oben_max(x: np.ndarray, n: int) -> np.ndarray:
    """y[r] = max(x[r .. r + n]) per column (sliding maximum looking down, exact via doubling)."""
    n = int(n)
    if n <= 0:
        return x
    laenge = n + 1
    m, p = x.copy(), 1
    while p * 2 <= laenge:
        s = np.full_like(m, 0)
        s[:-p] = m[p:]
        m, p = np.maximum(m, s), p * 2
    rest = laenge - p
    if rest:
        s = np.full_like(m, 0)
        s[:-rest] = m[rest:]
        m = np.maximum(m, s)
    return m


def _teile(m: np.ndarray) -> list[np.ndarray]:
    """Connected components (4-neighbourhood) of a small bool mask, one mask per component."""
    rest, out = m.copy(), []
    h, w = m.shape
    for y0, x0 in zip(*np.nonzero(m)):
        if not rest[y0, x0]:
            continue
        t = np.zeros_like(m)
        stapel = [(y0, x0)]
        while stapel:
            y, x = stapel.pop()
            if 0 <= y < h and 0 <= x < w and rest[y, x]:
                rest[y, x], t[y, x] = False, True
                stapel += [(y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)]
        out.append(t)
    return out


def tuer_teile(tuer: np.ndarray, luecke: int) -> list[np.ndarray]:
    """Components of the body's black fill that are a door, window or loophole: at most `luecke` wide and compact (at
    least 2×2 and 60 % filled, or at most 2 pixels). Wider components are shadow behind a projection (harbour anchor),
    thin ones are drawing inside the body (anchor lines)."""
    out = []
    for t in _teile(tuer):
        ys, xs = np.nonzero(t)
        bw, bh = xs.max() - xs.min() + 1, ys.max() - ys.min() + 1
        if bw <= luecke and (t.sum() <= 2 or (min(bw, bh) >= 2 and t.sum() >= 0.6 * bw * bh)):
            out.append(t)
    return out


def _tueren(tuer: np.ndarray, rein: np.ndarray, dunkel: np.ndarray, f: int, luecke: int) -> np.ndarray:
    """Doors and windows of the original on the HD grid (half an original column wider on each side, as the HD image
    may be offset), bounded below by the bottom edge of the wall: the lowest pure pixel in wall columns, and above the
    door the line between the wall columns left and right of it. The block thus protects only the door, not the shadow
    below its threshold in the HD image. Components wider than `luecke` or thin drawing (anchor lines) are no door."""
    hd_h, hd_w = rein.shape
    out = np.zeros_like(rein)
    for t in tuer_teile(tuer, luecke):
        ys, xs = np.nonzero(t)
        if dunkel[ys.min() * f:(ys.max() + 1) * f, xs.min() * f:(xs.max() + 1) * f].mean() < 0.3:
            continue                     # not dark in the HD image: drawing (anchor lines), no opening
        y0, y1 = max(ys.min() * f - f // 2, 0), min((ys.max() + 2) * f, hd_h)   # the threshold may be one row lower
        x0, x1 = max(xs.min() * f - f // 2, 0), min((xs.max() + 1) * f + f // 2, hd_w)   # the HD door may be offset
        spalten = np.arange(x0, x1)
        tuer_sp = (spalten >= xs.min() * f) & (spalten < (xs.max() + 1) * f)
        tief = np.full(len(spalten), np.nan)
        wand = ys.max() * f              # a wall column reaches at least down to the last door row

        def unterkante(x):
            r = np.flatnonzero(rein[y0:y1, x])
            return y0 + r.max() + 1 if r.size else y0

        for i, x in enumerate(spalten):   # next to the door: bottom edge of the wall in this column (lowest pure pixel)
            u = unterkante(x)
            if not tuer_sp[i] and u >= wand:
                tief[i] = u                  # wall reaches the bottom; otherwise door (offset in HD) or dark corner
        for x in (x0 - 1 - f // 4, x1 + f // 4):   # support points outside the box
            u = unterkante(min(max(x, 0), hd_w - 1))
            spalten, tief = np.append(spalten, x), np.append(tief, u if u >= wand else y1)
        ok = ~np.isnan(tief)
        ordnung = np.argsort(spalten[ok], kind="stable")
        grenze = np.interp(np.arange(x0, x1), spalten[ok][ordnung], tief[ok][ordnung])   # above the door: straight line
        zeilen = np.arange(y0, y1)[:, None]
        out[y0:y1, x0:x1] |= zeilen < np.round(grenze)[None, :]
    return out


def _verbunden(m: np.ndarray, saat: np.ndarray, schritte: int) -> np.ndarray:
    """Pixels of m connected to saat through m (8-neighbourhood; geodesic dilation, at most `schritte` steps)."""
    r = m & saat
    for _ in range(int(schritte)):
        neu = _weiten8(r, 1) & m
        if (neu == r).all():
            break
        r = neu
    return r


def _rein(rgb: np.ndarray, alpha: np.ndarray, p: dict) -> np.ndarray:
    """Certainly body: bright enough and chromatic (gold, orange, also the dark brown of the shaded side)."""
    return (_luma(rgb) >= float(p["l_rein"])) & (rgb[..., 0] - rgb[..., 2] >= float(p["rb_rein"])) & (alpha > 0.5)


def _dunkel(rgb: np.ndarray, alpha: np.ndarray, p: dict) -> np.ndarray:
    """Shadow-like: opaque, dark and achromatic (shadow, outline, door)."""
    return (alpha > 0.5) & (_luma(rgb) < float(p["dunkel_l"])) & (np.abs(rgb[..., 0] - rgb[..., 2]) < float(p["dunkel_c"]))


def _zone(o: np.ndarray, hd: np.ndarray, s_o: np.ndarray, tuer: np.ndarray, p: dict) -> np.ndarray:
    """Shadow region of the HD image (step 2) on an analysis grid of `analyse` pixels per original pixel: thick dark
    regions (opening with `dick` original pixels; thin outlines drop out) connected to the original's shadow, excluding
    doors and windows, dilated by `rand` original pixels (outline and edge blending at the shadow). The HD shadow may
    differ from the original's; outlines away from the shadow are kept."""
    h, w = o.shape[:2]
    g = int(p["analyse"])
    k = np.asarray(Image.fromarray(hd, "RGBA").resize((w * g, h * g), Image.BOX), np.float64)
    rgb, alpha = k[..., :3], k[..., 3] / 255
    dunkel = _dunkel(rgb, alpha, p)
    r = max(1, round(float(p["dick"]) * g))
    dick = _weiten8(~_weiten8(~dunkel, r), r) & dunkel
    tuer_g = _tueren(tuer, _rein(rgb, alpha, p), dunkel, g, int(p["luecke"]))
    oeffnung = np.zeros_like(tuer)
    for t in tuer_teile(tuer, int(p["luecke"])):
        oeffnung |= t
    saat = _hoch(_weiten8(s_o, int(p["naehe"])) & ~_weiten8(oeffnung, 1), g) & dick & ~tuer_g   # windows never seed
    schatten = _verbunden(dick & ~tuer_g, saat, 8 * g * (h + w))
    zone_g = _weiten8(schatten, max(1, round(float(p["rand"]) * g))) & ~tuer_g
    f = hd.shape[1] // w
    zeilen, spalten = (np.arange(h * f) * g) // f, (np.arange(w * f) * g) // f
    return zone_g[zeilen][:, spalten]


def grundriss_iso(fleck: np.ndarray, steigung: float = 0.5) -> np.ndarray:
    """Full footprint of a building icon derived from the visible shadow (hut: small square, house: L shape, castle and
    harbour: large square). In the original the body hides the upper part of the shadow area. Bottom edge = bottom of
    the visible shadow per column (V for the rhombus, W for the L); top edge = the two isometric edges (`steigung`,
    S2: 1:2) rising from the left and right end of the shadow to the apex under the body. Uses only the position of the
    visible shadow, no coordinates. Returns coverage 0..1 (edge smoothed along the top), same shape as fleck."""
    m = fleck > 0.5
    spalten = np.flatnonzero(m.any(0))
    if spalten.size < 2:
        return np.zeros_like(fleck)
    xl, xr = int(spalten[0]), int(spalten[-1])
    yl, yr = float(np.flatnonzero(m[:, xl]).mean()), float(np.flatnonzero(m[:, xr]).mean())
    h, w = fleck.shape
    xs = np.arange(w, dtype=np.float64)
    oben = np.maximum(yl - steigung * (xs - xl), yr - steigung * (xr - xs))
    unten = np.where(m.any(0), (h - 1) - np.argmax(m[::-1], axis=0), -1).astype(np.float64)
    ys = np.arange(h, dtype=np.float64)[:, None]
    deckung = np.clip(ys - oben[None, :] + 0.5, 0, 1) * (ys <= unten[None, :])
    deckung[:, :xl] = 0
    deckung[:, xr + 1:] = 0
    return deckung


def polygon_deckung(polygone: list, form: tuple[int, int], f: int) -> np.ndarray:
    """Coverage 0..1 of the polygons (points [x, y] in original pixels, pixel (0, 0) covers [0, 1)²) on the grid
    original × f (`form` = HD height, width): fraction of the UEBERABTASTUNG² sample points per pixel inside a polygon
    (even-odd rule per polygon, union over polygons). Pure numpy, no library rasteriser, so pixels are reproducible."""
    h, w = form
    s = UEBERABTASTUNG
    ys = (np.arange(h * s, dtype=np.float64) + 0.5) / (f * s)
    xs = (np.arange(w * s, dtype=np.float64) + 0.5) / (f * s)
    px, py = np.meshgrid(xs, ys)
    innen = np.zeros(px.shape, bool)
    for poly in polygone:
        pts = np.asarray(poly, np.float64)
        if pts.ndim != 2 or pts.shape[0] < 3 or pts.shape[1] != 2:
            raise OhneschattenFehler(f"Polygon mit {len(poly)} Punkten (mindestens 3, je [x, y])")
        drin = np.zeros(px.shape, bool)
        for (x0, y0), (x1, y1) in zip(pts, np.roll(pts, -1, axis=0)):
            if y0 == y1:
                continue
            quer = (y0 > py) != (y1 > py)
            xk = x0 + (py - y0) * (x1 - x0) / (y1 - y0)
            drin ^= quer & (px < xk)
        innen |= drin
    return innen.reshape(h, s, w, s).mean(axis=(1, 3))


def trennen(o: np.ndarray, hd: np.ndarray, p: dict | None = None) -> tuple[np.ndarray, np.ndarray, dict]:
    """Split original RGBA and HD RGBA (original × f) into (koerper RGBA, bodenfleck RGBA, info), same size as hd."""
    p = parameter(p)
    o, hd = np.asarray(o, np.uint8), np.asarray(hd, np.uint8)
    h, w = o.shape[:2]
    f = hd.shape[1] // w
    if f < 1 or hd.shape[:2] != (h * f, w * f):
        raise OhneschattenFehler(f"HD-Bild {hd.shape[1]}×{hd.shape[0]} ist kein ganzes Vielfaches von {w}×{h}")
    k_o, s_o = maske(o, p)
    if not s_o.any():
        raise OhneschattenFehler("Original ohne Schatten")
    tuer = k_o & (o[..., :3] == np.asarray(p["schatten_rgb"], np.uint8)).all(-1)   # doors, windows: filled gaps
    rgb = hd[..., :3].astype(np.float64)
    alpha = hd[..., 3].astype(np.float64) / 255
    rein = _rein(rgb, alpha, p)
    zone = _zone(o, hd, s_o, tuer, p) & ~_tueren(tuer, rein, _dunkel(rgb, alpha, p), f, int(p["luecke"]))
    chroma = rgb[..., 0] - rgb[..., 2]   # shadow and grey edges are achromatic, gold and orange chromatic
    sicher = zone & _dunkel(rgb, alpha, p)
    c0 = min(max(float(np.median(chroma[sicher])) if sicher.any() else 0.0, 0.0), C0_MAX)
    farbe, bekannt = _tragen(rgb, rein, int(np.ceil(float(p["saum"]) * f)))
    a = np.clip((chroma - c0) / np.maximum(farbe[..., 0] - farbe[..., 2] - c0, 1e-6), 0, 1)
    a = np.where(bekannt, a, 0.0)
    a = np.where(rein, 1.0, a)
    a = nb.gauss_fein(a, float(p["glatt"])) if float(p["glatt"]) > 0 else a   # keeps wall texture noise out of the edge
    halt = _verbunden(np.where(zone, a >= 0.5, True), ~zone, 4 * round(float(p["rand"]) * f) + 4)   # no islands
    kante = nb.gauss_fein(halt.astype(np.float64), float(p["kante"])) if float(p["kante"]) > 0 else halt * 1.0
    a = np.where(zone & (halt | bekannt), kante, np.where(zone, 0.0, 1.0))   # soft edge only with pure colour
    neu_rgb = np.where((zone & ~rein & bekannt)[..., None], farbe, rgb)
    alpha_k = alpha * a
    # fragments: anything not connected to the pure body through opaque pixels (shadow tips, noise); doors lie at most
    # `luecke` original pixels away from the wall
    alpha_k *= _verbunden(alpha_k > 0, rein & (alpha_k > 0.5), (int(p["luecke"]) + 1) * f)
    koerper = np.dstack([np.clip(np.round(neu_rgb), 0, 255), np.round(alpha_k * 255)]).astype(np.uint8)
    koerper[alpha_k * 255 < 0.5] = 0
    fleck = alpha - alpha_k
    unter = _nach_oben_max(fleck, round(float(p["unter_koerper"]) * f)) * alpha_k
    fleck = np.maximum(fleck, unter)
    if p["grundriss"] not in GRUNDRISSE:
        raise OhneschattenFehler(f"grundriss {p['grundriss']!r}: erwartet {', '.join(GRUNDRISSE)}")
    if p["grundriss"] == "polygon":   # version 4: shape from the polygons alone, also under the body (which floats above)
        if not p["polygone"]:
            raise OhneschattenFehler("grundriss polygon ohne polygone")
        fleck = polygon_deckung(p["polygone"], hd.shape[:2], f)
        if float(p["weich"]) > 0:
            fleck = nb.gauss_fein(fleck, float(p["weich"]) * f)
    elif p["grundriss"] == "iso":
        fleck = np.maximum(fleck, grundriss_iso(fleck, float(p["steigung"])))
    if p["grundriss"] != "polygon" and float(p["weich"]) > 0:   # soft outer edge: full coverage inside, fading outwards
        fleck = np.maximum(fleck, nb.gauss_fein(fleck, float(p["weich"]) * f) * (1 - alpha_k))   # never under the body
    bodenfleck = np.zeros_like(hd)
    bodenfleck[..., 3] = np.clip(np.round(fleck * 255), 0, 255).astype(np.uint8)
    info = {"faktor": f, "c0": round(c0, 1), "zone_px": int(zone.sum()),
            "entfernt": round(float((alpha - alpha_k).sum() / max(alpha.sum(), 1e-9)), 4),
            "schatten_o": int(s_o.sum()), "koerper_o": int(k_o.sum())}
    return koerper, bodenfleck, info


def messen(o: np.ndarray, hd: np.ndarray, koerper: np.ndarray, bodenfleck: np.ndarray | None = None,
           p: dict | None = None) -> dict:
    """Metrics of the separation:
    rest      fraction of dark HD pixels in the original's shadow (eroded by 1 original pixel, alignment does not
              matter) that are still dark and opaque in the body (alpha ≥ 0.5); denominator at least f². Target 0.
    saum      fraction of dark achromatic pixels (luma < dunkel_l, |R − B| < dunkel_c, alpha ≥ 0.25) on the cut edge of
              the body (at most 2 pixels from a removed pixel, excluding door surroundings). A black fringe scores high.
    tuer      fraction of the original's door and window pixels (`tuer_teile`, without the bottom row) that stay opaque.
    erhalten  fraction of the original's opaque body pixels (core eroded by 1 original pixel) that stay opaque and
              unchanged in the body. Target 1.
    fleck     fraction of the removed alpha that ends up in the ground spot (None without ground spot). Target 1."""
    p = parameter(p)
    o, hd, k = (np.asarray(x, np.uint8) for x in (o, hd, koerper))
    h, w = o.shape[:2]
    f = hd.shape[1] // w
    k_o, s_o = maske(o, p)
    schwarz = (o[..., :3] == np.asarray(p["schatten_rgb"], np.uint8)).all(-1) & (o[..., 3] > 0)
    a_q, a_k = hd[..., 3] / 255.0, k[..., 3] / 255.0
    s_kern = _hoch(s_o & ~_weiten8(~s_o, 1), f) & _dunkel(hd[..., :3].astype(np.float64), a_q, p)
    rgb = k[..., :3].astype(np.float64)
    dunkel = (_luma(rgb) < float(p["dunkel_l"])) & (np.abs(rgb[..., 0] - rgb[..., 2]) < float(p["dunkel_c"]))
    rest = float(((a_k >= 0.5) & dunkel & s_kern).sum() / max(s_kern.sum(), f * f))   # denominator at least one original pixel
    t_o = np.zeros_like(k_o)
    for t in tuer_teile(k_o & schwarz, int(p["luecke"])):
        t_o |= t
    weg = (a_q - a_k) > 0.5
    rand = _weiten8(weg, 2) & ~weg & (a_k >= 0.25) & ~_hoch(_weiten8(t_o, 1), f)   # the door threshold is not a fringe
    saum = float((rand & dunkel).sum() / max(rand.sum(), 1))
    t_o &= np.vstack([t_o[1:], np.zeros((1, w), bool)])          # the bottom row of each door does not count (threshold)
    t = _hoch(t_o, f) & (a_q >= 0.5)
    tuer = float(((a_k >= 0.5) & t).sum() / max(t.sum(), 1)) if t.any() else 1.0
    innen = _hoch(k_o & ~schwarz & ~_weiten8(~k_o, 1), f) & (a_q >= 0.5)
    erhalten = float((innen & (np.abs(a_k - a_q) < 1e-3)).sum() / max(innen.sum(), 1))
    out = {"rest": round(rest, 4), "saum": round(saum, 4), "tuer": round(tuer, 4), "erhalten": round(erhalten, 4),
           "fleck": None}
    if bodenfleck is not None:
        b = np.asarray(bodenfleck, np.uint8)[..., 3] / 255.0
        d = np.clip(a_q - a_k, 0, 1)
        out["fleck"] = round(float(np.minimum(b, d).sum() / max(d.sum(), 1e-9)), 4)
    return out
