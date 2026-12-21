"""Brightness per colour region relative to the original: deterministic L* correction, numpy and Pillow only, no GPU
and no regeneration.

Nation colour correction (kern_rfr/volksfarbe.py) only shifts a*/b*, never L*. A model that paints a roof or material
brighter than the original keeps it that bright. This step brings the mean brightness of selected colour regions back
to the original, preserving the model's lighting and detail as ratios.

Regions are selected by a rule over the colour regions of the original, never by image coordinates. The rule lives in
the prompt database (`deploy/promptdb/gebaeude/<id>.json`, field `nachfaerben.helligkeit`) and is carried into the
recipe as stage `helligkeit` (block `sommer`, per building):

    {"farbton": [lo, hi]?,    hue of the region in the original in degrees (a*/b* angle), lo > hi wraps around 360
     "chroma_min": c?, "chroma_max": c?,   chroma C*ab of the region in the original
     "oben_min": t?, "oben_max": t?,       vertical position in the sprite, 0 bottom, 1 top (mean of rows)
     "anteil_min": a?,        smallest region (share of the sprite), default ANTEIL_MIN
     "richtung": "beide"|"dunkler"|"heller",   default "dunkler"
     "staerke": 0..1, "toleranz": L*, "kappe": L*, "sigma": original pixels,
     "versatz": L*?,          target = L* of the original + versatz (−10 = clearly darker than the original), default 0
     "farbe": 0..1?}          move a*/b* of the region towards the original (hue and chroma), default 0 = L* only

Computation: regions = k-means of the building's original colours (Lab, L* weighted half, deterministic, K classes)
with a majority filter (`klassen`); per region the mean L* of original and candidate over the same pixels (candidate
alpha-weighted, averaged to original size). For the selected classes the target is L_orig + `versatz`, with dead zone
`toleranz`, `staerke`, direction and cap; this yields a factor g = target / L_kand. The factor is spread over the image
by soft class membership (Gaussian `sigma`; unselected classes carry 1) and multiplies L* of every HD pixel, so the
texture's light/shadow ratio is preserved; alpha is unchanged. With `farbe`, a*/b* of each selected region are shifted
additively by `farbe` × (mean original − mean candidate), capped per axis by `kappe`, through the same soft membership;
the a*/b* spread of the texture is preserved. A second pass remeasures and corrects the remainder (soft edges of small
regions, gamut limits for dark saturated materials). Inputs are only per-class means of the original, no pixels.
"""
import numpy as np

from kern_rfr import farbe as fp
from kern_rfr.volksfarbe import auf_original

FASSUNG = 2
K = 6                # classes per building
KLASSE_MIN = 0.03    # smaller classes are merged into the nearest one
GLAETTUNG = 2        # majority filter over (2r+1)² original pixels: dither of light and dark pixels forms one region
ANTEIL_MIN = 0.02
VORGABE = {"richtung": "dunkler", "staerke": 1.0, "toleranz": 1.5, "kappe": 20.0, "sigma": 1.5,
           "anteil_min": ANTEIL_MIN, "versatz": 0.0, "farbe": 0.0}
VERSATZ_MAX = 30.0
DURCHGAENGE = 2      # a second pass remeasures and corrects the remainder (soft edges, gamut limits)
AUSWAHL = ("farbton", "chroma_min", "chroma_max", "oben_min", "oben_max")
RICHTUNGEN = ("beide", "dunkler", "heller")
FELDER = set(VORGABE) | set(AUSWAHL) | {"grund", "fassung"}


def regel_pruefen(regel) -> list[str]:
    """Structural rule check: only known fields, numbers within range, hue as [lo, hi] in degrees."""
    if not isinstance(regel, dict):
        return ["helligkeit: Objekt erwartet"]
    f = [f"helligkeit: Feld {k!r} unbekannt" for k in regel if k not in FELDER]
    zahl = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)  # noqa: E731
    if "farbton" in regel:
        t = regel["farbton"]
        if not (isinstance(t, list) and len(t) == 2 and all(zahl(x) and 0 <= x <= 360 for x in t)):
            f.append("helligkeit: farbton = [lo, hi] in Grad 0–360")
    for k in ("chroma_min", "chroma_max", "toleranz", "kappe", "sigma"):
        if k in regel and not (zahl(regel[k]) and regel[k] >= 0):
            f.append(f"helligkeit: {k} ≥ 0 erwartet")
    if "versatz" in regel and not (zahl(regel["versatz"]) and abs(regel["versatz"]) <= VERSATZ_MAX):
        f.append(f"helligkeit: versatz in ±{VERSATZ_MAX:g} L* erwartet")
    for k in ("oben_min", "oben_max", "staerke", "anteil_min", "farbe"):
        if k in regel and not (zahl(regel[k]) and 0 <= regel[k] <= 1):
            f.append(f"helligkeit: {k} in 0–1 erwartet")
    if regel.get("richtung", "dunkler") not in RICHTUNGEN:
        f.append(f"helligkeit: richtung {'|'.join(RICHTUNGEN)} erwartet")
    return f


def parameter(regel: dict) -> dict:
    """Complete stage parameters (defaults filled in, `grund` kept as text)."""
    return {**VORGABE, "fassung": FASSUNG, **{k: v for k, v in regel.items() if k != "fassung"}}


def klassen(o: np.ndarray, k: int = K) -> tuple[np.ndarray, np.ndarray]:
    """Colour regions of the original → (class image H×W, −1 transparent; centres Lab): k-means of the original colours
    (L* weighted half, deterministic), classes that are too small dissolved, then a majority filter so the palette
    graphic forms one region per material instead of splitting into light and dark (otherwise every dark class would
    measure "too bright" in the smoother HD image and every light class "too dark")."""
    o = np.asarray(o)
    sel = o[..., 3] >= fp.ALPHA_MIN
    if not sel.any():
        return np.full(sel.shape, -1), np.zeros((0, 3))
    code = o[..., :3][sel].astype(np.int64) @ np.array([65536, 256, 1], np.int64)
    codes, inv, anz = np.unique(code, return_inverse=True, return_counts=True)
    farben = np.stack([codes >> 16, (codes >> 8) & 255, codes & 255], -1)
    x = fp.lab(farben).copy()
    x[:, 0] *= fp.L_GEWICHT
    gew = anz / anz.sum()
    z = fp._kmeans(x, gew, min(k, len(farben)))
    for _ in range(k):
        zu = np.argmin(((x[:, None] - z[None]) ** 2).sum(2), 1)
        anteil = np.bincount(zu, gew, len(z))
        if anteil.min() >= KLASSE_MIN or len(z) == 1:
            break
        z = np.delete(z, np.argmin(anteil), 0)
    z = z[np.lexsort((z[:, 2], z[:, 1], z[:, 0]))]
    zu = np.argmin(((x[:, None] - z[None]) ** 2).sum(2), 1)
    roh = np.full(sel.shape, -1)
    roh[sel] = zu[inv.ravel()]
    zaehl = np.stack([fp._box((roh == i).astype(np.float64), GLAETTUNG) for i in range(len(z))])
    kl = np.where(sel, np.argmax(zaehl, 0), -1)
    z = z.copy()
    z[:, 0] /= fp.L_GEWICHT
    return kl, z


def _farbton(ab) -> float:
    return float((np.degrees(np.arctan2(ab[1], ab[0])) + 360) % 360)


def _im_bereich(h: float, t) -> bool:
    lo, hi = t
    return lo <= h <= hi if lo <= hi else (h >= lo or h <= hi)


def gewaehlt(f: dict, regel: dict) -> bool:
    """Whether the rule matches region `f` (measurements of the original)."""
    p = parameter(regel)
    if f["anteil"] < p["anteil_min"]:
        return False
    if "farbton" in p and not _im_bereich(f["farbton"], p["farbton"]):
        return False
    return (f["chroma"] >= p.get("chroma_min", 0) and f["chroma"] <= p.get("chroma_max", 1e9)
            and f["oben"] >= p.get("oben_min", 0) and f["oben"] <= p.get("oben_max", 1))


def messen(orig, kand, regel: dict | None = None, kl: np.ndarray | None = None) -> dict:
    """Per region of the original: share, position, hue, chroma, L* of original and candidate (same core pixels),
    selected by `regel`. Plus L* over all selected regions (area-weighted). Returns {"flaechen", "gewaehlt_l"}."""
    o = np.asarray(orig)
    lab_k, ak = auf_original(kand, o)
    if kl is None:
        kl, _ = klassen(o)
    lab_o = fp.lab(o[..., :3])
    h = o.shape[0]
    ys = np.broadcast_to(1.0 - np.arange(h)[:, None] / max(h - 1, 1), kl.shape)
    gesamt = max(int((kl >= 0).sum()), 1)
    out = []
    for c in range(int(kl.max()) + 1):
        m = kl == c
        if not m.any():
            continue
        kern = m & (ak >= 0.5)
        if kern.sum() < 1:
            continue
        ab = lab_o[kern][:, 1:].mean(0)
        abk = lab_k[kern][:, 1:].mean(0)
        e = {"klasse": c, "anteil": round(float(m.sum() / gesamt), 4), "oben": round(float(ys[m].mean()), 3),
             "farbton": round(_farbton(ab), 1), "chroma": round(float(np.hypot(*ab)), 2),
             "l_orig": round(float(lab_o[kern][:, 0].mean()), 2), "l_kand": round(float(lab_k[kern][:, 0].mean()), 2),
             "ab_orig": [round(float(x), 2) for x in ab], "ab_kand": [round(float(x), 2) for x in abk],
             "px": int(kern.sum())}
        e["gewaehlt"] = bool(regel is not None and gewaehlt(e, regel))
        out.append(e)
    g = [e for e in out if e["gewaehlt"]]
    w = np.array([e["anteil"] for e in g])
    gl = None
    if g:
        gl = {"orig": round(float((w * [e["l_orig"] for e in g]).sum() / w.sum()), 2),
              "kand": round(float((w * [e["l_kand"] for e in g]).sum() / w.sum()), 2)}
    return {"flaechen": out, "gewaehlt_l": gl}


def _delta(e: dict, p: dict) -> float:
    d = e["l_orig"] + p["versatz"] - e["l_kand"]
    if p["richtung"] == "dunkler" and d > 0 or p["richtung"] == "heller" and d < 0:
        return 0.0
    d = np.sign(d) * max(abs(d) - p["toleranz"], 0.0) * p["staerke"]
    return float(np.clip(d, -p["kappe"], p["kappe"]))


def korrigieren(orig, kand, regel: dict) -> tuple[np.ndarray, dict]:
    """Move L* (and with `farbe` a*/b*) of the selected regions towards the original (see module docstring).
    Returns (rgba uint8 at candidate size, info)."""
    o, k = np.asarray(orig), np.asarray(kand)
    p = parameter(regel)
    kl, _ = klassen(o)
    m = messen(o, k, regel, kl)
    ziel, info = {}, []
    for e in m["flaechen"]:
        if not e["gewaehlt"]:
            continue
        d = _delta(e, p)
        v = np.zeros(2)
        if p["farbe"] > 0:
            v = np.clip((np.array(e["ab_orig"]) - e["ab_kand"]) * p["farbe"], -p["kappe"], p["kappe"])
        ziel[e["klasse"]] = (e["l_kand"] + d, np.array(e["ab_kand"]) + v)
        info.append({"klasse": e["klasse"], "l_orig": e["l_orig"], "l_kand": e["l_kand"], "dl": round(d, 2),
                     "faktor": round((e["l_kand"] + d) / max(e["l_kand"], 1e-3), 4),
                     "dab": [round(float(x), 2) for x in v]})
    if not info or all(abs(x["dl"]) < 1e-9 and not any(x["dab"]) for x in info) or p["staerke"] <= 0:
        return k.copy(), {"fassung": FASSUNG, "flaechen": info, "geaendert": False}
    gew = {e["klasse"]: fp._gauss((kl == e["klasse"]).astype(np.float64), p["sigma"]) for e in m["flaechen"]}
    out = k.copy()
    for n in range(DURCHGAENGE):
        if n:
            m = messen(o, out, regel, kl)
        out = _anwenden(o, out, m["flaechen"], ziel, gew, p["farbe"] > 0)
    return out, {"fassung": FASSUNG, "flaechen": info, "geaendert": True}


def _anwenden(o, k, flaechen, ziel, gew, farbe: bool) -> np.ndarray:
    """One pass: per region a factor on L* (target/actual) and a shift of a*/b* (target − actual), blended by soft
    class membership; unselected regions carry 1 or 0 respectively."""
    from PIL import Image
    h, w = o.shape[:2]
    f = k.shape[1] // w
    g = np.stack([gew[e["klasse"]] for e in flaechen])
    faktor, dab = [], []
    for e in flaechen:
        zl, zab = ziel.get(e["klasse"], (e["l_kand"], np.array(e["ab_kand"])))
        faktor.append(zl / e["l_kand"] if e["l_kand"] > 1e-3 else 1.0)
        dab.append(zab - e["ab_kand"])
    summe = g.sum(0)

    def feld(werte, leer):
        x = (g * np.asarray(werte, np.float64)[:, None, None]).sum(0) / np.maximum(summe, 1e-6)
        x = np.where(summe > 1e-6, x, leer)
        return np.asarray(Image.fromarray(x.astype(np.float32), "F").resize((w * f, h * f), Image.BILINEAR), np.float64)

    lab = fp.lab(k[..., :3])
    lab[..., 0] = np.clip(lab[..., 0] * feld(faktor, 1.0), 0, 100)
    if farbe:
        for j in (0, 1):
            lab[..., 1 + j] += feld([v[j] for v in dab], 0.0)
    sel = k[..., 3] > 0
    out = k.copy()
    out[..., :3][sel] = fp.rgb(lab[sel])
    return out
