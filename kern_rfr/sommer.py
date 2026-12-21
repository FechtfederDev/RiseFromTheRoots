"""Summer buildings: turns the approved raw image of a building (output of stage `erzeugen`, a master at detail factor
F_m) into the texture package image with shadow, wall light and open door. Used by the setup (kern_rfr/sommerbau.py).
numpy and Pillow only.

Pipeline per building (`gebaeude`):
1. nation colour correction, version 3 (kern_rfr/volksfarbe.korrigieren) on the master, profile and parameters from
   the recipe (statistics, no pixels);
1b. brightness per colour region relative to the original (kern_rfr/helligkeit.korrigieren), only with a recipe rule;
2. area-average the master down to the target factor (`flaeche_runter`: exact area filter, premultiplied alpha);
3. shadow: original shadow upscaled with LANCZOS;
4. wall light (method a_gefuehrt, kern_rfr/wandlicht.karte_rampen with palette PAL5), encoded at half resolution;
5. open door derived from the downscaled image (kern_rfr/tuer.ableiten, soft or sharp), light cropped from the map.
"""
import numpy as np
from PIL import Image

from kern_rfr import helligkeit as hell
from kern_rfr import tuer as tuer_kern
from kern_rfr import volksfarbe
from kern_rfr import wandlicht as wl

LICHT_VERFAHREN = "a_gefuehrt"
FAKTOR_MAX = 16   # game engine (HdAssets.cpp) accepts factors 1–16 per entry
VOLKSFARBE_PARAMETER = ("staerke", "kappe", "toleranz", "sigma", "l_staerke", "l_kappe")


def _flaechengewichte(quelle: int, ziel: int) -> np.ndarray:
    """Matrix target×source: overlap of each target pixel with the source pixels, each row normalized to 1 (exact area
    average; Pillow's BOX only samples pixel centres for non-integer ratios)."""
    k = quelle / ziel
    lo = np.arange(ziel)[:, None] * k
    px = np.arange(quelle)[None, :]
    w = np.clip(np.minimum(lo + k, px + 1) - np.maximum(lo, px), 0, None)
    return (w / w.sum(1, keepdims=True)).astype(np.float32)


def flaeche_runter(rgba: np.ndarray, breite: int, hoehe: int) -> np.ndarray:
    """Area-average RGBA down to breite×hoehe, colour weighted by alpha (premultiplied) so no background colour bleeds
    into the silhouette. Works for non-integer ratios (13 → 4); computed in float32, rounded to 8 bit at the end."""
    h, b = rgba.shape[:2]
    a = rgba.astype(np.float32) / 255
    vm = np.concatenate([a[..., :3] * a[..., 3:], a[..., 3:]], -1)
    wy, wx = _flaechengewichte(h, hoehe), _flaechengewichte(b, breite)
    v = np.einsum("ij,jkc->ikc", wy, vm)
    v = np.einsum("kl,ilc->ikc", wx, v)
    al = v[..., 3:]
    farbe = np.where(al > 1e-6, v[..., :3] / np.maximum(al, 1e-6), 0)
    out = np.concatenate([farbe, al], -1)
    return np.ascontiguousarray(np.clip(np.rint(out * 255), 0, 255).astype(np.uint8))




def licht_kodieren(w: np.ndarray, alpha: np.ndarray, bereich: float) -> np.ndarray:
    """Wall light map (full resolution, log2) → byte map at half resolution."""
    return wl.kodieren(wl.halbieren(w, alpha), bereich)


def licht_karte(orig: np.ndarray, hd: np.ndarray, palette: np.ndarray, f: int, bereich: float) -> np.ndarray:
    """Wall light map of a building, method a_gefuehrt (palette ramps of the original, CPU only)."""
    return wl.karte_rampen(orig, hd, palette, f, gefuehrt=True, bereich=bereich)


def tuer_licht(w: np.ndarray, dx: int, dy: int, tuer_bild: np.ndarray, bereich: float) -> np.ndarray:
    """Light of the open door: crop of the building light map at (dx, dy) HD pixels, 0 outside the door."""
    ta = tuer_bild[..., 3].astype(np.float32) / 255
    wt = wl.ausschnitt(w, dx, dy, tuer_bild.shape[1], tuer_bild.shape[0])
    wt = np.where(ta >= wl.ALPHA_MIN, wt, 0.0).astype(np.float32)
    return licht_kodieren(wt, ta, bereich)


def volksfarbe_anwenden(roh: np.ndarray, orig: np.ndarray, stufe: dict) -> np.ndarray:
    """Apply recipe stage `volksfarbe` ({"profil", "parameter"}) to the raw image."""
    par = {x: stufe["parameter"][x] for x in VOLKSFARBE_PARAMETER}
    par["grau_c"] = stufe["parameter"].get("grau_c")          # missing in version 1/2 stages: no neutral-colour protection
    return volksfarbe.korrigieren(stufe["profil"], orig, roh, **par)[0]


def schatten(orig_schatten: np.ndarray, f: int, groesse: tuple[int, int] | None = None) -> np.ndarray:
    """Upscale the shadow with LANCZOS to groesse · f (groesse = logical size w, h; defaults to the image size, i.e. the
    original shadow bitmap)."""
    b, h = groesse or orig_schatten.shape[1::-1]
    return np.asarray(Image.fromarray(np.ascontiguousarray(orig_schatten), "RGBA").resize((b * f, h * f), Image.LANCZOS))


def gebaeude(roh: np.ndarray, orig: np.ndarray, faktor: int, volksfarbe_stufe: dict | None = None,
             orig_schatten: np.ndarray | None = None, palette: np.ndarray | None = None, bereich: float = 1.5,
             tuer: dict | None = None, rand: int = 0, helligkeit: dict | None = None) -> dict:
    """One building → {"bild", "schatten", "licht", "licht_w", "tuer", "tuer_licht", "faktor", "master_faktor", "masse"}.
    roh: master RGBA ((groesse + 2·rand) · F_m); orig: original RGBA; palette: enables wall light (else no light);
    tuer: {"orig": open door RGBA, "x0", "y0" (base origin − door origin), "verfahren": weich|scharf}.
    helligkeit: parameters of stage `helligkeit` (rule, kern_rfr/helligkeit.py) or None.
    Missing parts are None. Raises ValueError on a size mismatch."""
    gh, gb = orig.shape[:2]
    fm = roh.shape[1] // (gb + 2 * rand)
    if fm < 1 or roh.shape[:2] != ((gh + 2 * rand) * fm, (gb + 2 * rand) * fm):
        raise ValueError(f"Rohbild {roh.shape[1]}×{roh.shape[0]} ≠ (Original {gb}×{gh} + 2·Rand {rand}) × F")
    r = rand * fm
    hd = np.ascontiguousarray(roh[r:r + gh * fm, r:r + gb * fm])
    if volksfarbe_stufe is not None:
        hd = volksfarbe_anwenden(hd, orig, volksfarbe_stufe)
    if helligkeit:
        hd = hell.korrigieren(orig, hd, helligkeit)[0]
    f = fm
    if 0 < faktor < fm:
        hd, f = flaeche_runter(hd, gb * faktor, gh * faktor), faktor
    if f > FAKTOR_MAX:
        hd, f = np.asarray(Image.fromarray(hd, "RGBA").resize((gb * FAKTOR_MAX, gh * FAKTOR_MAX), Image.LANCZOS)), FAKTOR_MAX
    out = {"bild": hd, "faktor": f, "master_faktor": fm, "schatten": None, "licht": None, "licht_w": None,
           "tuer": None, "tuer_licht": None, "masse": None}
    if orig_schatten is not None:
        out["schatten"] = schatten(orig_schatten, f)
    if palette is not None:
        w = licht_karte(orig, hd, palette, f, bereich)
        out["licht_w"], out["licht"] = w, licht_kodieren(w, hd[..., 3].astype(np.float32) / 255, bereich)
    if tuer is not None:
        out["tuer"], out["masse"] = tuer_kern.ableiten(orig, tuer["orig"], hd, tuer["x0"], tuer["y0"], f, None,
                                                       tuer.get("verfahren") or "weich")
        if out["licht_w"] is not None:
            out["tuer_licht"] = tuer_licht(out["licht_w"], tuer["x0"] * f, tuer["y0"] * f, out["tuer"], bereich)
    return out
