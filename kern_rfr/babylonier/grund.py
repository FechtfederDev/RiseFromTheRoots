"""Building blocks of the Babylonian figures: indexed images, palette, loading and writing, compositing, colour transfer.

All work happens on indexed images (uint8) in the palette space of Spikeone's walking set (the palette of his BMPs;
transparency = index of colour ff008f, player colour 128-131), so the output is written losslessly as 8-bit BMPs in the
lstpacker naming scheme. The Roman originals come from the player's own S2 copy (`Originale`, via kern_rfr/lst.py) and
are mapped into this palette space by their RGB colour (PAL5).
"""
import json
import re
from pathlib import Path

import numpy as np
from PIL import Image

from kern_rfr import lst

SPIELER = (128, 129, 130, 131)
IMGDIR = ["E", "SE", "SW", "W", "NW", "NE"]
# Player colour in RttR: a BMP pixel is player colour if its RGB equals PAL5 128-131 (blue, light to dark)
PAL5_SPIELER = ((0, 211, 247), (0, 123, 219), (0, 55, 191), (0, 0, 167))
# Fixed blue tones of the figures (apron, belt, shield emblem) that become player colour: 195 -> 130, 196 -> 129
BLAU = (195, 196)
NUM_BODY_IMAGES = 96        # JOBS.BOB: archive index of an overlay = overlay index + 96
JOBS_OVERLAYS = 2269        # overlays in the original JOBS.BOB (0-2268); new images are appended after them
ROM_BOBS = "ROM_BOBS"
JOBS = "JOBS"


class Zustand:
    """Source folder (artwork by Spikeone), tables and originals of one build (`einrichten`)."""
    quelle: Path | None = None
    tabellen: dict | None = None
    originale = None
    pal: np.ndarray | None = None
    trans: int | None = None
    idx: dict | None = None


Z = Zustand()


def einrichten(quelle: Path, tabellen: dict, originale) -> None:
    """Set the source folder, the tables (kampf, treffer, links) and the originals of the player before each build."""
    Z.quelle, Z.tabellen, Z.originale = Path(quelle), tabellen, originale
    Z.pal = Z.trans = Z.idx = None


def palette() -> np.ndarray:
    """Palette of the walking set (256x3), taken from image 859 (all images of the set share it)."""
    if Z.pal is None:
        f = next((Z.quelle / "laufset").glob("859.*.bmp"))
        p = np.array(Image.open(f).getpalette(), np.uint8).reshape(-1, 3)
        Z.pal = np.zeros((256, 3), np.uint8)
        Z.pal[:len(p)] = p
    return Z.pal


def trans_index() -> int:
    if Z.trans is None:
        Z.trans = int(np.where((palette() == (255, 0, 143)).all(1))[0][0])
    return Z.trans


def farbindex() -> dict:
    """RGB -> lowest palette index outside the player colours (and other than transparency)."""
    if Z.idx is None:
        Z.idx = {}
        for i, c in enumerate(palette()):
            if i in SPIELER or tuple(c) == (255, 0, 143):
                continue
            Z.idx.setdefault(tuple(int(x) for x in c), i)
    return Z.idx


class Bild:
    """Indexed image with origin (nx, ny): drawn at position - (nx, ny)."""

    def __init__(self, a: np.ndarray, nx: int, ny: int):
        self.a, self.nx, self.ny = a.astype(np.uint8), nx, ny

    @property
    def h(self): return self.a.shape[0]
    @property
    def w(self): return self.a.shape[1]

    def maske(self): return self.a != trans_index()

    def spiegeln(self):
        """Mirror horizontally; the origin moves along (mirror axis = origin column)."""
        return Bild(self.a[:, ::-1], self.w - 1 - self.nx, self.ny)


def helligkeit(c) -> float:
    return 0.2126 * float(c[0]) + 0.7152 * float(c[1]) + 0.0722 * float(c[2])


def spielerstufen(blau=BLAU, stufen=SPIELER) -> dict:
    """Blue index -> player colour index: for each blue tone the closest step (RGB) of the PAL5 ramp."""
    pal = palette().astype(int)
    out = {}
    for i in blau:
        d = [sum((pal[i][c] - PAL5_SPIELER[k][c]) ** 2 for c in range(3)) for k in range(len(stufen))]
        out[i] = stufen[d.index(min(d))]
    return out


def zu_spielerfarbe(b: Bild, blau=BLAU, stufen=SPIELER) -> Bild:
    """Turn all pixels of the fixed blue tones into player colour (indices 128-131)."""
    tab = spielerstufen(blau, stufen)
    a = b.a.copy()
    for von, nach in tab.items():
        a[b.a == von] = nach
    return Bild(a, b.nx, b.ny)


def _index_aus_rgb(rgb: np.ndarray, sichtbar: np.ndarray) -> np.ndarray:
    """RGB (HxWx3) -> indexed image; other colours go to the nearest palette colour (looked up once per colour)."""
    pal = palette().astype(int)
    fi = farbindex()
    out = np.full(rgb.shape[:2], trans_index(), np.uint8)
    rgb = rgb.astype(np.int32)
    schluessel = (rgb[..., 0] << 16) | (rgb[..., 1] << 8) | rgb[..., 2]
    sichtbar = sichtbar & (schluessel != (255 << 16 | 143))
    farben, wo = np.unique(schluessel[sichtbar], return_inverse=True)
    index = np.empty(len(farben), np.uint8)
    for j, f in enumerate(farben.tolist()):
        k = (f >> 16, (f >> 8) & 255, f & 255)
        index[j] = fi[k] if k in fi else int(((pal - k) ** 2).sum(1).argmin())
    out[sichtbar] = index[wo]
    return out


def aus_rgb(im: Image.Image, nx: int, ny: int) -> Bild:
    """RGB(A) image -> indexed image."""
    arr = np.asarray(im.convert("RGBA"))
    return Bild(_index_aus_rgb(arr[..., :3], arr[..., 3] >= 128), nx, ny)


def lade_bmp(p: Path) -> Bild:
    """Load a BMP of the artwork: P images as they are, RGB images via the palette (nx/ny from the file name)."""
    m = re.search(r"nx(-?\d+)\.ny(-?\d+)", p.name)
    nx, ny = (int(m.group(1)), int(m.group(2))) if m else (0, 0)
    im = Image.open(p)
    if im.mode == "P":
        a = np.asarray(im).copy()
        # Source BMPs mostly use the walking set palette; the transparent magenta may sit on another index. Images with a
        # different palette (e.g. the lynx) are mapped by colour.
        pal = np.array(im.getpalette()[:768], np.uint8).reshape(-1, 3)
        n = min(len(pal), 228)
        if not (pal[:n] == palette()[:n]).all():
            return aus_rgb(im.convert("RGB"), nx, ny)
        for i in np.where((pal == (255, 0, 143)).all(1))[0]:
            a[a == i] = trans_index()
        return Bild(a, nx, ny)
    return aus_rgb(im, nx, ny)


def schreibe_bmp(b: Bild, pfad: Path, index: int) -> Path:
    """lstpacker scheme: <index>.player.nx<X>.ny<Y>.bmp, 8 bit; player pixels carry the PAL5 colours."""
    pfad.mkdir(parents=True, exist_ok=True)
    im = Image.fromarray(b.a, "P")
    pal = palette().copy()
    pal[128:132] = PAL5_SPIELER
    im.putpalette(pal.flatten().tolist())
    f = pfad / f"{index}.player.nx{b.nx}.ny{b.ny}.bmp"
    im.save(f, format="BMP")
    return f


# ---- Originals from the player's S2 copy ----------------------------------------------------------------------------

def _datei(s2: Path, *teile: str) -> Path:
    """Case-insensitive path in the S2 copy (DATA/BOBS/JOBS.BOB)."""
    p = Path(s2)
    for t in teile:
        treffer = [x for x in p.iterdir() if x.name.upper() == t.upper()] if p.is_dir() else []
        if not treffer:
            raise FileNotFoundError(f"{'/'.join(teile)} fehlt in {s2}")
        p = treffer[0]
    return p


class Originale:
    """Images from ROM_BOBS.LST (CBOB) and JOBS.BOB of the player's S2 copy in the palette space of the walking set
    (decoded with PAL5, then RGB -> index; player colour 128-131 is kept)."""

    def __init__(self, s2: Path):
        self.s2 = Path(s2)
        self.pal5 = lst.palette_lesen(_datei(self.s2, "GFX", "PALETTE", "PAL5.BBM"))
        self._archiv: dict[str, list] = {}
        self._cache: dict[tuple, Bild] = {}
        self.sprites: list = []

    def _bilder(self, archiv: str) -> list:
        if archiv not in self._archiv:
            if archiv == ROM_BOBS:
                self._archiv[archiv] = lst.archiv_lesen(_datei(self.s2, "DATA", "CBOB", "ROM_BOBS.LST"), self.pal5)
            elif archiv == JOBS:
                self._archiv[archiv], self.sprites = lst.bob_lesen(_datei(self.s2, "DATA", "BOBS", "JOBS.BOB"), self.pal5)
            else:
                raise ValueError(archiv)
        return self._archiv[archiv]

    def bild(self, archiv: str, idx: int) -> Bild:
        if (archiv, idx) not in self._cache:
            b = self._bilder(archiv)[idx]
            if b is None or b.typ == lst.TYP_SCHATTEN:
                raise ValueError(f"{archiv} {idx}: kein Farbbild")
            rgba = b.rgba(self.pal5)
            a = _index_aus_rgb(rgba[..., :3], rgba[..., 3] >= 128)
            sp = b.spielerfarbe(self.pal5)
            if sp is not None:
                m = sp > 0
                a[m] = 128 + np.clip((sp.astype(int) - 1) // 64, 0, 3)[m]
            self._cache[(archiv, idx)] = Bild(a, b.nx, b.ny)
        return self._cache[(archiv, idx)]

    def jobs_links(self) -> list:
        """Sprites of JOBS.BOB: (overlay, ny offset) per sprite id."""
        self._bilder(JOBS)
        return self.sprites


def original(archiv: str, idx: int) -> Bild:
    return Z.originale.bild(archiv, idx)


# ---- Tables (from RttR: MilitaryConsts.cpp, mapping.links of the Babylonians; numbers only) ------------------------------

def tabellen_lesen(pfad: Path) -> dict:
    return json.loads(Path(pfad).read_text(encoding="utf-8"))


def kampf_tabelle(volk: str) -> list:
    """[rang][seite] = {"angriff": [8], "abwehr": [3][8], "treffer": id} (ids in ROM_BOBS.LST)."""
    return Z.tabellen["kampf"][volk]


def mapping_links_rttr() -> dict:
    """mapping.links of the Babylonians without the set: link index -> image index (Roman figures)."""
    return {int(k): v for k, v in Z.tabellen["links"].items()}


def sprite_id(bob_id: int, schritt: int, dick: int, richtung: int) -> int:
    """Link index = ((bobId*8 + schritt)*2 + dick)*6 + richtung (ArchivItem_Bob / mapping.links)."""
    return ((bob_id * 8 + schritt) * 2 + dick) * 6 + richtung


def mapping_neu(links: dict, nur_jobs=range(93, 99), erster=JOBS_OVERLAYS) -> tuple[dict, dict]:
    """Point the link indices of the Babylonian jobs to new overlays past the end of the original JOBS.BOB.
    Returns (link index -> new overlay index, old -> new overlay index)."""
    sel = {k: v for k, v in links.items() if k // 96 in nur_jobs}
    alt = sorted(set(sel.values()))
    neu = {a: erster + i for i, a in enumerate(alt)}
    return {k: neu[v] for k, v in sorted(sel.items())}, neu


def schreibe_links(links: dict, pfad: Path, kopf: str = ""):
    z = [f"# {kopf}"] if kopf else []
    z += [f"{k}\t{v}" for k, v in sorted(links.items())]
    pfad.write_text("\n".join(z) + "\n", encoding="utf-8")


# ---- Compositing and colour transfer ---------------------------------------------------------------------------------

def komposit(teile, rand=2):
    """teile: list of (image, dx, dy) with dx, dy = origin offset; later parts are drawn over earlier ones."""
    x0 = min(-(b.nx) + dx for b, dx, dy in teile) - rand
    y0 = min(-(b.ny) + dy for b, dx, dy in teile) - rand
    x1 = max(-(b.nx) + dx + b.w for b, dx, dy in teile) + rand
    y1 = max(-(b.ny) + dy + b.h for b, dx, dy in teile) + rand
    c = np.full((y1 - y0, x1 - x0), trans_index(), np.uint8)
    for b, dx, dy in teile:
        px, py = -b.nx + dx - x0, -b.ny + dy - y0
        m = b.maske()
        c[py:py + b.h, px:px + b.w][m] = b.a[m]
    return Bild(c, -x0, -y0)


def jobs_figur(bob_id: int, richtung: int, schritt: int, dick: int = 0, ueberlagerung_dy: int = -1) -> Bild:
    """Roman (original) figure: body + overlay. The overlay offset dy comes from the link table."""
    ov, dy = Z.originale.jobs_links()[sprite_id(bob_id, schritt, dick, richtung)]
    koerper = original(JOBS, (dick * 6 + richtung) * 8 + schritt)
    uebl = original(JOBS, 96 + ov)
    return komposit([(koerper, 0, 0), (uebl, 0, dy * ueberlagerung_dy)])


def zuschneiden(b: Bild) -> Bild:
    ys, xs = np.where(b.maske())
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    return Bild(b.a[y0:y1, x0:x1], b.nx - x0, b.ny - y0)


def umfaerben(b: Bild, tabelle: dict, regeln: list | None = None) -> Bild:
    """Palette mapping. regeln: (from_index, from_row, to_row, to_index), rows counted from the topmost used row;
    a rule takes precedence over the table."""
    a = b.a.copy()
    ys = np.where(b.maske().any(1))[0]
    top = int(ys.min())
    for y in range(a.shape[0]):
        for x in range(a.shape[1]):
            v = int(b.a[y, x])
            if v == trans_index():
                continue
            nv = None
            for von, z0, z1, nach in regeln or ():
                if v == von and z0 <= y - top < z1:
                    nv = nach
                    break
            a[y, x] = nv if nv is not None else tabelle.get(v, v)
    return Bild(a, b.nx, b.ny)


def sil_abs(b: Bild) -> set:
    """Silhouette in coordinates relative to the origin."""
    ys, xs = np.where(b.maske())
    return {(int(x) - b.nx, int(y) - b.ny) for x, y in zip(xs, ys)}


def ausrichten(kunst: Bild, ziel: Bild, fenster: int = 8):
    """Shift `kunst` so that its silhouette best covers that of `ziel` (IoU). Returns (image, iou, (dx, dy))."""
    A = {(x, y) for x, y in zip(*[v.tolist() for v in np.where(kunst.maske())[::-1]])}
    Zs = sil_abs(ziel)
    best = None
    ax, ay = min(x for x, _ in A), min(y for _, y in A)
    zx, zy = min(x for x, _ in Zs), min(y for _, y in Zs)
    for dx in range(zx - ax - fenster, zx - ax + fenster + 1):
        for dy in range(zy - ay - fenster, zy - ay + fenster + 1):
            S = {(x + dx, y + dy) for x, y in A}
            iou = len(S & Zs) / len(S | Zs)
            if best is None or iou > best[0]:
                best = (iou, dx, dy)
    iou, dx, dy = best
    return Bild(kunst.a, -dx, -dy), iou, (dx, dy)


def uebertragen(form: Bild, spender: Bild, zeilengewicht: float = 2.0, ferne: float | None = None,
                ferne_tabelle: dict | None = None, haut: dict | None = None, haut_ok: tuple = ()) -> Bild:
    """Colour transfer: keep the silhouette of `form`, each pixel takes the colour of the nearest pixel of `spender`
    (distance: columns weight 1, rows `zeilengewicht`). Farther than `ferne`: `ferne_tabelle[form colour]`. If the form
    colour is in `haut` and the donor colour is not in `haut_ok`, the skin stays (`haut[form colour]`)."""
    sp = sil_abs(spender)
    farbe = {k: int(spender.a[k[1] + spender.ny, k[0] + spender.nx]) for k in sp}
    pts = np.array(sorted(sp))
    out = np.full_like(form.a, trans_index())
    for (x, y) in sil_abs(form):
        d = (pts[:, 0] - x) ** 2 + ((pts[:, 1] - y) * zeilengewicht) ** 2
        i = int(d.argmin())
        k = tuple(int(v) for v in pts[i])
        v = farbe[k]
        if ferne is not None and d[i] ** 0.5 > ferne:
            v = (ferne_tabelle or {}).get(int(form.a[y + form.ny, x + form.nx]), v)
        f = int(form.a[y + form.ny, x + form.nx])
        if haut and f in haut and v not in haut_ok:
            v = haut[f]
        out[y + form.ny, x + form.nx] = v
    return Bild(out, form.nx, form.ny)


def abdecken(ueberl: Bild, koerper: Bild, farbe: int) -> tuple[Bild, int]:
    """Fill body pixels the overlay does not cover with `farbe` in the overlay (otherwise the original body would show
    through). Returns (image, number of filled pixels)."""
    fehl = sil_abs(koerper) - sil_abs(ueberl)
    if not fehl:
        return ueberl, 0
    teile = [(ueberl, 0, 0)]
    f = np.full((1, 1), farbe, np.uint8)
    for x, y in fehl:
        teile.append((Bild(f, -x, -y), 0, 0))
    return komposit(list(teile[1:]) + [teile[0]], rand=0), len(fehl)


def lade_hintergrund(p: Path, nx: int = 0, ny: int = 0) -> Bild:
    """Draft BMP with a plain background (top left pixel) -> cropped indexed image without background."""
    a = np.array(Image.open(p).convert("RGB"))
    bg = tuple(int(v) for v in a[0, 0])
    rgba = np.dstack([a, np.where((a == bg).all(2), 0, 255).astype(np.uint8)])
    return zuschneiden(aus_rgb(Image.fromarray(rgba), nx, ny))
