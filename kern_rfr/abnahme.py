"""Acceptance of a recomputed image without a reference image.

Different hardware does not reproduce a recipe pixel-exactly. Pixel equality (`ergebnis_pixel_sha256`) remains the fast
confirmation; otherwise `beurteilen` decides from two sources:
  (a) the original, available locally: size, silhouette, edge positions, colour, fine detail;
  (b) a few metrics per recipe entry (`KENNZAHLEN`, nine numbers over the whole image, computed from the approved image).
The metrics are means and ratios without spatial information: no image or preview can be reconstructed from them."""
import numpy as np
from PIL import Image, ImageFilter

from . import ausrichtung, farbe, nachbearbeitung, texte

KENNZAHLEN = ("faktor", "deckung", "struktur", "l_mittel", "a_mittel", "b_mittel", "l_streuung", "farb_streuung", "fein")


def _runter(x: np.ndarray, f: int) -> np.ndarray:
    h, w = x.shape[0] // f, x.shape[1] // f
    return x.reshape(h, f, w, f, *x.shape[2:]).mean((1, 3))


def messen(bild: Image.Image, original: Image.Image) -> dict:
    """Measurements of a result image against its original. `groesse_ok` False: not an integer multiple, no further
    values. Otherwise KENNZAHLEN (without spatial information) and the values against the original: `fehlt` (share of the
    original silhouette without coverage), `aussen` (coverage outside the silhouette dilated by one original pixel),
    `farb_abstand` (Lab, coarse over 3 original pixels), `magenta` (share of key residue)."""
    o = np.asarray(original.convert("RGBA"))
    q = np.asarray(bild.convert("RGBA"))
    oh, ow = o.shape[:2]
    f = q.shape[1] // ow
    if f < 1 or q.shape[:2] != (oh * f, ow * f):
        return {"groesse_ok": False, "groesse": [q.shape[1], q.shape[0]], "original": [ow, oh]}
    deck = q[..., 3] >= 128
    sil = o[..., 3] >= 128
    m = {"groesse_ok": True, "faktor": f}
    n_sil = max(int(sil.sum()), 1)
    alpha = _runter(q[..., 3].astype(np.float64) / 255, f)
    weit = np.asarray(Image.fromarray(sil.astype(np.uint8) * 255).filter(ImageFilter.MaxFilter(3))) > 0
    m["deckung"] = float(alpha.sum() / n_sil)
    m["fehlt"] = float((sil & (alpha < 0.5)).sum() / n_sil)
    m["aussen"] = float((alpha * ~weit).sum() / max(alpha.sum(), 1e-9))
    if not deck.any():
        return {**m, "leer": True}
    m["leer"] = False
    m["magenta"] = nachbearbeitung.chroma_reste(Image.fromarray(q, "RGBA"))
    lo, lq = farbe.lab(o), farbe.lab(q)
    v = lq[deck]
    m["l_mittel"], m["a_mittel"], m["b_mittel"] = (float(x) for x in v.mean(0))
    m["l_streuung"] = float(v[:, 0].std())
    m["farb_streuung"] = float(np.hypot(v[:, 1].std(), v[:, 2].std()))
    # Fine detail: mean brightness step to the right and lower neighbour inside the shape (noise high, flat area zero)
    dx, dy = deck[:, 1:] & deck[:, :-1], deck[1:] & deck[:-1]
    sprung = [np.abs(np.diff(lq[..., 0], axis=1))[dx], np.abs(np.diff(lq[..., 0], axis=0))[dy]]
    m["fein"] = float(np.concatenate(sprung).mean()) if dx.any() or dy.any() else 0.0
    # Coarse colour against the original (Gaussian over 3 original pixels, only where both are opaque)
    ma = deck.astype(np.float64)
    gew = _runter(ma, f)
    lq_o = _runter(lq * ma[..., None], f) / np.maximum(gew[..., None], 1e-6)
    beide = (sil & (gew > 0.5)).astype(np.float64)
    if beide.any():
        d = np.stack([farbe._weich(lq_o[..., c], beide, 3.0) - farbe._weich(lo[..., c], beide, 3.0) for c in range(3)], -1)
        m["farb_abstand"] = float(np.linalg.norm(d, axis=-1)[beide > 0].mean())
    else:
        m["farb_abstand"] = 100.0
    a = o[..., 3:4] / 255.0
    o_luma = ausrichtung.luma(((o[..., :3] * a + ausrichtung.BODEN * (1 - a)) / 255).astype(np.float32)).astype(np.float64)
    m["struktur"] = float(ausrichtung._struktur(o_luma, Image.fromarray(q, "RGBA"), ow, oh))
    return m


def kennzahlen(bild: Image.Image, original: Image.Image) -> dict:
    """KENNZAHLEN of an approved image for its recipe entry (rounded, numbers only)."""
    m = messen(bild, original)
    if not m["groesse_ok"] or m["leer"]:
        raise ValueError("kein brauchbares Bild für Kennzahlen")
    return {k: round(m[k], 3) if k != "faktor" else m[k] for k in KENNZAHLEN}


def runden(m: dict) -> dict:
    return {k: round(v, 3) if isinstance(v, float) else v for k, v in m.items()}


# Limits against the original (always apply, even without metrics in the entry)
AUSSEN_MAX = 0.02          # coverage outside the silhouette: leftover ground or background, shifted image
DECKUNG = (0.6, 1.4)       # coverage relative to the original silhouette
MAGENTA_MAX = 0.05         # key colour residue
FARBE_MAX = 16.0           # coarse colour (Lab) against the original
STRUKTUR_MIN = 0.3         # edges at the same positions as in the original
# Limits against the metrics of the approved image
DECKUNG_AB = 0.08
STRUKTUR_AB = 0.2
MITTEL_AB = 4.0            # mean colour per Lab axis
STREUUNG = (0.7, 1.4)      # ratio of brightness and colour spread
FARB_STREUUNG_AB = 4.0     # a small absolute difference in colour spread also passes (near-grey images: the ratio is meaningless)
FEIN = (0.55, 1.8)         # ratio of fine detail: below means washed out, above means noise


def beurteilen(m: dict, soll: dict | None = None) -> list[str]:
    """Reasons to reject an image with measurements `m` (empty = accepted). `soll`: metrics of the recipe entry; without
    them only the limits against the original apply."""
    if not m.get("groesse_ok"):
        return [texte.m("ab.groesse", ist=m.get("groesse"), soll=m.get("original"))]
    if m["leer"]:
        return [texte.m("ab.leer")]
    g = []

    def pruefe(ok: bool, text: str):
        if not ok:
            g.append(text)
    pruefe(m["aussen"] <= AUSSEN_MAX, texte.m("ab.aussen", x=m["aussen"]))
    pruefe(m["magenta"] <= MAGENTA_MAX, texte.m("ab.magenta", x=m["magenta"]))
    if not soll:
        pruefe(DECKUNG[0] <= m["deckung"] <= DECKUNG[1], texte.m("ab.deckung", x=m["deckung"]))
        pruefe(m["farb_abstand"] <= FARBE_MAX, texte.m("ab.farbe", x=m["farb_abstand"]))
        pruefe(m["struktur"] >= STRUKTUR_MIN, texte.m("ab.kanten", x=m["struktur"]))
        pruefe(m["fein"] > 0, texte.m("ab.einfarbig"))
        return g
    pruefe(m["faktor"] == soll["faktor"], texte.m("ab.faktor", ist=m["faktor"], soll=soll["faktor"]))
    pruefe(abs(m["deckung"] - soll["deckung"]) <= DECKUNG_AB, texte.m("ab.deckung.soll", ist=m["deckung"], soll=soll["deckung"]))
    pruefe(m["struktur"] >= soll["struktur"] - STRUKTUR_AB, texte.m("ab.kanten.soll", ist=m["struktur"], soll=soll["struktur"]))
    farb = max(abs(m[k] - soll[k]) for k in ("l_mittel", "a_mittel", "b_mittel"))
    pruefe(farb <= MITTEL_AB, texte.m("ab.mittel", x=farb))

    def verhaeltnis(k: str) -> float:
        return m[k] / max(soll[k], 1e-3)
    pruefe(STREUUNG[0] <= verhaeltnis("l_streuung") <= STREUUNG[1], texte.m("ab.kontrast", x=verhaeltnis("l_streuung")))
    pruefe(STREUUNG[0] <= verhaeltnis("farb_streuung") <= STREUUNG[1] or abs(m["farb_streuung"] - soll["farb_streuung"]) <= FARB_STREUUNG_AB,
           texte.m("ab.buntheit", x=verhaeltnis("farb_streuung")))
    pruefe(FEIN[0] <= verhaeltnis("fein") <= FEIN[1], texte.m("ab.verwaschen" if verhaeltnis("fein") < 1 else "ab.rauschen", x=verhaeltnis("fein")))
    return g
