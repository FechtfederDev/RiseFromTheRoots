"""Babylonian scout (job 98) with lynx: 6 directions x 8 steps as overlays.

Source per direction (order of the images in the archive: E, SE, SW, W, NW, NE):
  E  (0)  drawing by Spikeone (quelle/erkunder_e, JOBS.BOB 726, 732, ...), unchanged.
  NE (5)  drawing by Spikeone (github.com/Spikeone/rttr_babylonian SingleGraphics/BabScout/bab_right_up), aligned by
          silhouette (IoU) to the player's Roman scout facing NE.
  W  (3)  E mirrored (S2 also mirrors W from E).
  NW (4)  pose of the Roman facing NW from the player's S2 copy, colours by nearest neighbour from the mirrored NE drawing.
  SE (1), SW (2)  pose of the Roman from the player's S2 copy with a mapped palette and elements of the drawn look.
Body pixels of the original body that the overlay does not cover are then filled (abdecken), and the lynx (artwork by
Spikeone, 6 directions x 6 steps) is added to the same overlay.
"""
import numpy as np

from .grund import Bild, JOBS, Z, abdecken, ausrichten, jobs_figur, komposit, lade_bmp, lade_hintergrund, original, \
    umfaerben, uebertragen, zuschneiden

JOB = 98
ROEMER_BOB = 35           # JOB_SPRITE_CONSTS Scout: -35 + NATION_RTTR_TO_S2[Romans]*6
BILD0 = 726               # image index of step 0, direction 0 (mapping.links, job 98)
LUCHS_BILD0 = 1800        # 6 steps per direction: 1800 + 6*richtung + schritt
LUCHS_SCHATTEN0 = 1840    # one shadow image per direction

# lynx step (6 images) for each scout step (8 steps)
LUCHS_SCHRITT = [0, 1, 2, 2, 3, 4, 4, 5]
# Offset of the lynx origin from the scout origin (dx, dy) per direction, and whether it is drawn behind the scout.
# The lynx follows the scout: shifted against the walking direction and slightly down (closer to the viewer).
# Variant A: NE/NW with the lynx in front of the scout, covering his legs.
# Variant B: NE/NW further to the side (+-4 px) and behind the scout, so both stay readable.
LUCHS_VARIANTEN = {
    "A": {0: (-13, 2, True), 1: (-9, -4, True), 2: (9, -4, True), 3: (13, 2, True), 4: (9, 5, False), 5: (-9, 5, False)},
    "B": {0: (-13, 2, True), 1: (-9, -4, True), 2: (9, -4, True), 3: (13, 2, True), 4: (13, 4, True), 5: (-13, 4, True)},
}
LUCHS_VERSATZ = LUCHS_VARIANTEN["B"]
# Pixels of the Roman shape farther than NW_FERNE from the donor (protruding arm, foot) get the skin or shoe colour of the
# drawn ("admin") look instead of the skirt colour of the nearest donor pixel.
NW_FERNE = 2.3
NW_FERNE_TABELLE = {29: 170, 30: 171, 31: 172, 208: 171, 217: 171, 219: 174, 77: 168}
NW_HAUT = {29: 170, 30: 171, 31: 172}     # Roman skin (arms, legs, face) -> skin tone of the admin look
NW_HAUT_OK = (168, 169, 170, 171, 172, 103)   # donor colours allowed on skin and hair
NW_UEBERTRAGEN = True      # False: NW as the mirror image of NE (for comparison only)

PARAMETER = {
    "kopf_zeilen": 7,        # rows from the topmost pixel row that count as head
    "rock_ab": 11,           # row from which the tunic colour becomes the turquoise skirt
    "haar": {8: 168, 9: 168, 10: 169, 11: 170, 25: 168, 40: 169, 42: 169},
    "haut": {29: 170, 30: 171, 31: 172, 44: 171, 47: 172, 39: 172},
    "kittel_brust": {42: 170, 40: 169, 8: 168},
    "kittel_rock": {42: 143, 40: 142, 8: 143, 28: 144},
    "guertel": {28: 3, 25: 3},
    "fuss": {219: 174, 208: 171, 217: 171, 77: 170, 0: 168, 131: 171},
    "fuellfarbe": 171,       # body pixels not covered by the overlay
}
# The turquoise skirt becomes player colour (128 light to 131 dark), so that the owner of the scout can be recognised.
ROCK_SPIELER = {146: 128, 145: 128, 144: 129, 143: 130, 142: 131}
# Extra rules per (richtung, schritt): list of (from_index, from_row, to_row, to_index) for the palette mapping.
SONDER: dict = {}


# Match the drawn look of E/NE: golden collar below the head, golden belt above the skirt, black beard, eyes only white
# and pupil. Rows are relative to the topmost pixel row. Applies to the recoloured directions.
ADMIN_LOOK = {
    "kragen_zeilen": (7, 8),      # torso and player colour pixels in these rows -> gold
    "guertel_zeile": 10,          # all pixels of this row -> gold
    "bart_zeilen": (6, 7),        # skin in these rows near the face centre -> black
    "bart_halbbreite": 0,
    "gold_halbbreite": 3,         # collar and belt only on the torso: columns around its centre (row 9)
    "gold": 3, "schwarz": 103,
    "rumpf": (168, 169, 170, 128, 129, 130, 131),
    "haut": (170, 171, 172),
}


def admin_look(b: Bild) -> Bild:
    """Apply the elements of the admin look (collar, belt, beard) to a recoloured image."""
    a = b.a.copy()
    m = b.maske()
    top = int(np.where(m.any(1))[0].min())
    A = ADMIN_LOOK
    mitte = np.where(m[top + 9])[0].mean() if m[top + 9].any() else a.shape[1] / 2
    nah = lambda x: abs(x - mitte) <= A["gold_halbbreite"]  # noqa: E731
    for y in range(*[top + z for z in A["kragen_zeilen"]]):
        for x in range(a.shape[1]):
            if m[y, x] and int(a[y, x]) in A["rumpf"] and nah(x):
                a[y, x] = A["gold"]
    y = top + A["guertel_zeile"]
    for x in range(a.shape[1]):
        if m[y, x] and nah(x):
            a[y, x] = A["gold"]
    z0, z1 = [top + z for z in A["bart_zeilen"]]
    xs = [x for yy in range(z0, z1) for x in range(a.shape[1]) if m[yy, x] and int(a[yy, x]) in A["haut"]]
    if xs:
        cx = sum(xs) / len(xs)
        for yy in range(z0, z1):
            for x in range(a.shape[1]):
                if m[yy, x] and int(a[yy, x]) in A["haut"] and abs(x - cx) <= A["bart_halbbreite"]:
                    a[yy, x] = A["schwarz"]
    return Bild(a, b.nx, b.ny)


def recolor(roemer: Bild, richtung: int, schritt: int, admin: bool = True) -> Bild:
    """Recolour a Roman pose; admin=False applies the palette mapping only."""
    b = recolor_alt(roemer, richtung, schritt)
    return admin_look(b) if admin else b


def recolor_alt(roemer: Bild, richtung: int, schritt: int) -> Bild:
    p = PARAMETER
    k, r = p["kopf_zeilen"], p["rock_ab"]
    regeln = [(v, 0, k, n) for v, n in {**p["haut"], **p["haar"], 219: 219, 0: 103}.items()]
    regeln += [(v, k, r, n) for v, n in p["kittel_brust"].items()]
    regeln += [(v, r, 99, n) for v, n in p["kittel_rock"].items()]
    regeln += [(v, r + 4, 99, n) for v, n in p["fuss"].items()]
    return umfaerben(roemer, {**p["haut"], **p["guertel"]}, SONDER.get((richtung, schritt), []) + regeln)


def neu_e(schritt: int) -> Bild:
    return lade_bmp(next((Z.quelle / "erkunder_e").glob(f"{BILD0 + 6 * schritt}.*.bmp")))


def entwurf_ne(schritt: int) -> Bild:
    return lade_hintergrund(Z.quelle / "erkunder_ne" / f"bab_right_up_{schritt + 1:02d}_01.bmp")


def roh(richtung: int, schritt: int, admin: bool = True):
    """Scout without lynx and without filling. Returns (image, source, IoU or None)."""
    ziel = jobs_figur(ROEMER_BOB, richtung, schritt)
    if richtung == 0:
        return neu_e(schritt), "neu (Admin-Material)", None
    if richtung == 3:
        return neu_e(schritt).spiegeln(), "E gespiegelt", None
    if richtung == 5:
        b, iou, _ = ausrichten(entwurf_ne(schritt), ziel)
        return b, "Entwurf 2016 (GitHub bab_right_up)", iou
    if richtung == 4 and not NW_UEBERTRAGEN:
        b, iou, _ = ausrichten(entwurf_ne(schritt).spiegeln(), ziel)
        return b, "Entwurf 2016 gespiegelt (Fassung babylon2)", iou
    if richtung == 4:
        # S2 does not draw NW as the mirror image of NE (silhouette IoU 0.66-0.87): keep pose and silhouette of the Roman
        # facing NW and take the colours by nearest neighbour from the aligned, mirrored NE drawing.
        spender, iou, _ = ausrichten(entwurf_ne(schritt).spiegeln(), ziel)
        return uebertragen(ziel, spender, 2.0, NW_FERNE, NW_FERNE_TABELLE, NW_HAUT, NW_HAUT_OK), "Roemer-Pose NW, Farben vom NE-Entwurf (uebertragen)", iou
    return zuschneiden(recolor(ziel, richtung, schritt, admin)), "Roemer umgefaerbt" + (" + Admin-Look" if admin else ""), None


def luchs(richtung: int, schritt: int) -> Bild:
    return lade_bmp(next((Z.quelle / "luchs").glob(f"{LUCHS_BILD0 + 6 * richtung + LUCHS_SCHRITT[schritt]}.*.bmp")))


def erkunder(richtung: int, schritt: int, mit_luchs: bool = True, variante: str = "B", admin: bool = True):
    """Returns (overlay, info dict)."""
    b, herkunft, iou = roh(richtung, schritt, admin)
    body = original(JOBS, richtung * 8 + schritt)
    b, gefuellt = abdecken(b, body, PARAMETER["fuellfarbe"])
    a = b.a.copy()
    for von, nach in ROCK_SPIELER.items():
        a[b.a == von] = nach
    b = Bild(a, b.nx, b.ny)
    info = {"herkunft": herkunft, "iou": iou, "aufgefuellt": gefuellt}
    if mit_luchs:
        dx, dy, hinten = LUCHS_VARIANTEN[variante][richtung]
        l = luchs(richtung, schritt)
        teile = [(l, dx, dy), (b, 0, 0)] if hinten else [(b, 0, 0), (l, dx, dy)]
        b = komposit(teile, rand=0)
    return zuschneiden(b), info


def bildindex(richtung: int, schritt: int) -> int:
    return BILD0 + 6 * schritt + richtung


def alle(mit_luchs: bool = True, variante: str = "B"):
    return {bildindex(d, s): erkunder(d, s, mit_luchs, variante) for s in range(8) for d in range(6)}
