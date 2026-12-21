"""Nation colour correction: classes, measurement and correction of building colours per nation, numpy and Pillow only.

Colour classes are derived from the originals of all buildings of a nation; each class gets a target a*/b* (median of
the building means, per brightness band of the HD pixel). `korrigieren` shifts each HD pixel towards the target of its
class, weighted by soft class membership. Used by the setup via kern_rfr/sommer.py.
"""
import numpy as np

from kern_rfr import farbe as fp

K = 24
STAERKE = 1.0
KAPPE = 16.0
TOLERANZ = 0.5
SIGMA = 1.5
L_STAERKE = 0.0
L_KAPPE = 6.0
MIN_PX = 25          # core pixels required for a class to count in a building
MIN_ANTEIL = 0.015
FASSUNG = 2                      # profile without grau_quantil; profiles with grau_quantil are version 3
# Version 2: targets additionally per brightness band of the HD pixel (class means mix light and dark), core pixels are
# those whose 8 neighbours are all opaque (roof tile dithering is not core).
BAENDER = (35.0, 53.0, 72.0)     # band centres in L* of the HD pixel, linearly blended in between
MIN_PX_BAND = 25.0               # weighted core pixels required for a band to count in a building
MIN_GEB_BAND = 4                 # buildings required for a band to get its own target
# Version 3: neutral tones stay neutral. The class targets of grey palette colours are the nation median, which tends to
# be warm, and soft class boundaries carry roof shifts into stone. The a*/b* shift is therefore weighted by the chroma
# C*ab of the raw pixel: above GRAU_C[1] full shift towards the nation median, below GRAU_C[0] only towards the cool
# neutral target and never warmer than raw (Δa*, Δb* ≤ 0 per axis), smoothly blended in between (smoothstep).
GRAU_C = (8.0, 20.0)             # chroma C*ab of the HD raw pixel in Lab units: below neutral, above saturated
GRAU_QUANTIL = 0.3               # neutral target per class and band: quantile of building means per axis (0.5 = median, smaller = cooler)


def auf_original(kand, o):
    """Candidate (RGBA, integer multiple) reduced to original size, colour alpha-weighted → (lab, alpha)."""
    h, w = o.shape[:2]
    k = np.asarray(kand).astype(np.float64)
    f = k.shape[1] // w
    if f < 1 or k.shape[1] != w * f or k.shape[0] != h * f:
        raise ValueError(f"Kandidat {k.shape[:2]} ist kein ganzzahliges Vielfaches von {(h, w)}")
    al = k[..., 3] / 255.0
    rgb = (k[..., :3] * al[..., None]).reshape(h, f, w, f, 3).sum((1, 3))
    a = al.reshape(h, f, w, f).sum((1, 3))
    rgb = rgb / np.maximum(a, 1e-6)[..., None]
    return fp.lab(np.clip(rgb, 0, 255)), a / (f * f)


def zuordnen(o, zentren):
    """Class index per original pixel (-1 = transparent)."""
    o = np.asarray(o)
    x = fp.lab(o[..., :3]).copy()
    x[..., 0] *= fp.L_GEWICHT
    z = np.asarray(zentren, np.float64).copy()
    z[:, 0] *= fp.L_GEWICHT
    d = ((x[..., None, :] - z) ** 2).sum(-1)
    kl = np.argmin(d, -1)
    kl[o[..., 3] < fp.ALPHA_MIN] = -1
    return kl


def _kern(kl, c):
    return fp._box((kl == c).astype(np.float64), 1) > 8.5


def _deckend(o):
    """Pixels whose 3×3 neighbourhood in the original is fully opaque (no edge to transparency)."""
    return fp._box((np.asarray(o)[..., 3] >= fp.ALPHA_MIN).astype(np.float64), 1) > 8.5


def baendergewicht(l, baender=BAENDER):
    """Weight per band (…, nb) for HD brightness `l`: linear between band centres, fully in the edge band outside."""
    l = np.asarray(l, np.float64)
    b = np.asarray(baender, np.float64)
    w = np.zeros(l.shape + (len(b),))
    x = np.clip(l, b[0], b[-1])
    for i in range(len(b) - 1):
        m = (x >= b[i]) & (x <= b[i + 1])
        t_ = (x - b[i]) / (b[i + 1] - b[i])
        w[..., i] = np.where(m, 1 - t_, w[..., i])
        w[..., i + 1] = np.where(m, t_, w[..., i + 1])
    return w


def _ziel_ab(ab, quantil=0.5):
    """Target a*/b* from the building means: median per axis; for `quantil` ≠ 0.5, hue of the median and chroma at the
    quantile, so clearly saturated materials are not pulled towards the paler majority tone."""
    med = np.median(ab, 0)
    if abs(quantil - 0.5) < 1e-9:
        return [round(float(v), 2) for v in med]
    ch = np.hypot(*med)
    if ch < 1e-6:
        return [round(float(v), 2) for v in med]
    c = float(np.quantile(np.hypot(*ab.T), quantil))
    return [round(float(v), 2) for v in med / ch * c]


def _kuehl(ab, q):
    """Neutral target: quantile `q` of the building means per axis (q < 0.5 = cooler/paler than the median)."""
    return [round(float(v), 2) for v in np.quantile(ab, q, axis=0)]


def profil(paare, k=K, kern="deckend", baender=BAENDER, quantil=0.5, grau_quantil=None):
    """Classes from all originals, target a*/b* = median of the building means (per class and brightness band).
    `paare`: list of (orig_rgba, kand_rgba). kern: "deckend" (version 2) or "klasse" (version 1, 3×3 same class).
    grau_quantil: version 3, additionally per target `kuehl` = quantile of the building means per axis (neutral target)."""
    pix = np.concatenate([np.asarray(o)[np.asarray(o)[..., 3] >= fp.ALPHA_MIN][:, :3] for o, _ in paare])
    cols, n = np.unique(pix, axis=0, return_counts=True)
    x = fp.lab(cols).copy()
    x[:, 0] *= fp.L_GEWICHT
    z = fp._kmeans(x, n.astype(np.float64), k)
    z[:, 0] /= fp.L_GEWICHT
    z = z[np.lexsort((z[:, 2], z[:, 1], z[:, 0]))]      # stable order: by L*
    p = {"fassung": FASSUNG if kern == "deckend" else 1, "zentren": [[round(float(v), 2) for v in c] for c in z]}
    if kern == "deckend":
        p["kern"] = "deckend"
        p["baender"] = [float(b) for b in baender]
        if abs(quantil - 0.5) > 1e-9:
            p["quantil"] = quantil
        if grau_quantil is not None:
            p["fassung"] = 3
            p["grau_quantil"] = grau_quantil
    ms = [messen(p, o, kd) for o, kd in paare]
    ziele = []
    for c in range(len(z)):
        ab = np.array([m["klassen"][c]["ab"] for m in ms if c in m["klassen"]])
        ln = np.array([m["klassen"][c]["l"] for m in ms if c in m["klassen"]])
        zi = {"ab": _ziel_ab(ab, quantil) if len(ab) else None,
              "l": round(float(np.median(ln)), 1) if len(ln) else None, "gebaeude": int(len(ab))}
        if grau_quantil is not None and len(ab):
            zi["kuehl"] = _kuehl(ab, grau_quantil)
        if "baender" in p:
            bz = []
            for i in range(len(p["baender"])):
                bab = np.array([m["klassen"][c]["baender"][i] for m in ms
                                if c in m["klassen"] and m["klassen"][c]["baender"][i] is not None])
                bz.append({"ab": _ziel_ab(bab, quantil), "gebaeude": int(len(bab)),
                           **({"kuehl": _kuehl(bab, grau_quantil)} if grau_quantil is not None else {})}
                          if len(bab) >= MIN_GEB_BAND else None)
            zi["baender"] = bz
        ziele.append(zi)
    p["ziele"] = ziele
    return p


def messen(p, orig, kand):
    """Per class the candidate's mean a*/b* and L* over the core pixels (version 2 additionally per brightness band);
    only classes with sufficient area."""
    o = np.asarray(orig)
    lab_k, ak = auf_original(kand, o)
    kl = zuordnen(o, p["zentren"])
    gesamt = max(int((kl >= 0).sum()), 1)
    neu = p.get("kern") == "deckend"
    deck = _deckend(o) if neu else None
    bw = baendergewicht(lab_k[..., 0], p["baender"]) if neu else None
    out = {}
    for c in range(len(p["zentren"])):
        m = (kl == c)
        if m.sum() < gesamt * MIN_ANTEIL:
            continue
        kern = m & (deck if neu else _kern(kl, c)) & (ak >= 0.5)
        if kern.sum() < MIN_PX:
            continue
        v = lab_k[kern]
        e = {"ab": [float(x) for x in v[:, 1:].mean(0)], "l": float(v[:, 0].mean()),
             "anteil": round(float(m.sum() / gesamt), 4), "px": int(kern.sum())}
        if neu:
            w = bw[kern]
            e["baender"] = [[float(x) for x in (w[:, i:i + 1] * v[:, 1:]).sum(0) / w[:, i].sum()]
                            if w[:, i].sum() >= MIN_PX_BAND else None for i in range(w.shape[1])]
        out[c] = e
    return {"klassen": out}


def grau_gewicht(c, grau_c=GRAU_C):
    """Share of the a*/b* shift per pixel from its chroma `c` (C*ab): 0 below grau_c[0], 1 above grau_c[1]."""
    t = np.clip((np.asarray(c, np.float64) - grau_c[0]) / max(grau_c[1] - grau_c[0], 1e-6), 0, 1)
    return t * t * (3 - 2 * t)


def korrigieren(p, orig, kand, staerke=STAERKE, kappe=KAPPE, toleranz=TOLERANZ, sigma=SIGMA,
                l_staerke=L_STAERKE, l_kappe=L_KAPPE, grau_c=GRAU_C):
    """grau_c=None: version 2 (full shift at any chroma), otherwise version 3 (neutral tones preserved, see GRAU_C)."""
    o, k = np.asarray(orig), np.asarray(kand)
    h, w = o.shape[:2]
    f = k.shape[1] // w
    m = messen(p, o, k)["klassen"]
    kl = zuordnen(o, p["zentren"])
    if not m or (staerke <= 0 and l_staerke <= 0):
        return k.copy(), {"fassung": p.get("fassung", 1), "klassen": 0}
    nb = len(p["baender"]) if "baender" in p else 1

    def schritt(zb, mb):
        d = np.array(zb) - np.array(mb)
        n = float(np.hypot(*d))
        if n > 1e-6:
            d = d * (max(n - toleranz, 0.0) / n) * staerke
            if np.hypot(*d) > kappe:
                d = d * kappe / np.hypot(*d)
        return d

    gew, delta = [], []
    for c, mm in sorted(m.items()):
        ziel = p["ziele"][c]
        # Neutral target only for neutral materials (chroma of the nation target below grau_c): saturated classes
        # contribute nothing to neutral pixels
        nk = 1.0 - float(grau_gewicht(np.hypot(*ziel["ab"]), grau_c)) if grau_c is not None else 1.0
        dk = []
        for i in range(nb):
            zi, mb = ziel, mm["ab"]
            if nb > 1 and ziel["baender"][i] is not None:
                # band with its own nation target but too little area in this building → leave unchanged
                zi = ziel["baender"][i]
                mb = mm["baender"][i] if mm["baender"][i] is not None else zi["ab"]
            d = schritt(zi["ab"], mb)
            dg = (schritt(zi["kuehl"], mb) if "kuehl" in zi else d) * nk      # version 3: cool target for neutral pixels
            dk.append([*d, *dg])
        dl = float(np.clip((ziel["l"] - mm["l"]) * l_staerke, -l_kappe, l_kappe))
        gew.append(fp._gauss((kl == c).astype(np.float64), sigma))
        delta.append([[d[0], d[1], dl, d[2], d[3]] for d in dk])
    gew = np.stack(gew)
    gew = gew / np.maximum(gew.sum(0), 1e-6)
    delta = np.array(delta)                                   # (classes, bands, 5): a*, b*, L*, neutral a* and b*
    from PIL import Image
    lab = fp.lab(k[..., :3])
    korr = np.zeros(lab.shape[:2] + (5,))
    bwg = baendergewicht(lab[..., 0], p["baender"]) if nb > 1 else np.ones(lab.shape[:2] + (1,))
    for i in range(nb):
        feld = np.tensordot(gew, delta[:, i], axes=(0, 0))
        gross = np.stack([np.asarray(Image.fromarray(feld[..., j].astype(np.float32), "F").resize(
            (w * f, h * f), Image.BILINEAR), np.float64) for j in range(5 if grau_c is not None else 3)], -1)
        korr[..., :gross.shape[-1]] += gross * bwg[..., i:i + 1]
    if grau_c is not None:
        # neutral pixels: never warmer than raw (Δa*, Δb* ≤ 0), fully towards the cool neutral target (profile `kuehl`)
        g = grau_gewicht(np.hypot(lab[..., 1], lab[..., 2]), grau_c)[..., None]
        korr[..., :2] = g * korr[..., :2] + (1 - g) * np.minimum(korr[..., 3:5], 0)
    lab[..., 1:] += korr[..., :2]
    lab[..., 0] = np.clip(lab[..., 0] + korr[..., 2], 0, 100)
    sel = k[..., 3] > 0
    out = k.copy()
    out[..., :3][sel] = fp.rgb(lab[sel])
    return out, {"fassung": 3 if grau_c is not None else p.get("fassung", 1), "klassen": len(m), "staerke": staerke,
                 "kappe": kappe, "toleranz": toleranz, "max_delta": round(float(np.hypot(delta[..., 0], delta[..., 1]).max()), 2)}
