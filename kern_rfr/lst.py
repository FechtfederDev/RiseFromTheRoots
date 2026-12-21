"""Reader for S2 graphics archives (`*.LST`) and palettes (`*.BBM`), standard library and numpy only (Pillow for
writing). Covers the building archives (`*_Z.LST`, `MBOB`) so that no RttR build is required. Format as in libsiedler2
(LoadLST, ArchivItem_Bitmap_RLE/_Player/_Shadow):

  Archive  uint16 0x4E20, uint32 count, per entry int16 used (1) and int16 type, then the payload of the type
  Bitmap   int16 nx, int16 ny, uint32 0, uint16 width, uint16 height, uint16 1, uint32 length, data
  Type 2   RLE: row offsets (height × uint16), per row (n coloured pixels, n indices, m transparent)…, 0xFF; finally 0xFF
  Type 4   player: per row a switch s: <0x40 s transparent, <0x80 s indices, <0xC0 s player colour pixels (one byte,
           index + 128), else s−0xC0 pixels of one index
  Type 7   shadow: like type 2, but without indices (grey and transparent pixels only)
  Palette  IFF: FORM, PBM, chunk CMAP with 768 bytes (RGB)
  BOB      (`bob_lesen`, JOBS.BOB, CARRIER.BOB; libsiedler2 ArchivItem_Bob): uint16 0x01F6, colour block of the bodies
           (uint16 0x01F5, uint16 length, bytes), 96 body images (each uint16 0x01F4, uint8 height, height × uint16 row
           starts absolute in the colour block, uint8 ny), 6 colour blocks (one per direction), uint16 n and n overlay
           images, uint16 m and m sprites (uint16 overlay, int16 ny offset). Images are encoded like type 4, 32 pixels
           wide, nx 16; overlay j has archive index 96 + j and uses the colour block of the direction of the first sprite
           that references it.

Output conventions: transparency is palette colour ff008f, shadows are black with alpha 0x40, player colour
(indices 128–131) is additionally returned as a greyscale image."""
import struct
from pathlib import Path

import numpy as np
from PIL import Image

TRANSPARENT = (0xFF, 0x00, 0x8F)
TYP_RLE, TYP_SPIELER, TYP_SCHATTEN = 2, 4, 7
TYP_PALETTE = 5


class LstFehler(ValueError):
    pass


def palette_lesen(pfad) -> np.ndarray:
    """256×3 uint8 from a BBM file (IFF, chunk CMAP)."""
    d = Path(pfad).read_bytes()
    if d[:4] != b"FORM" or d[8:12] != b"PBM ":
        raise LstFehler("keine BBM-Palette")
    p = 12
    while p + 8 <= len(d):
        name, laenge = d[p:p + 4], struct.unpack(">I", d[p + 4:p + 8])[0]
        if name == b"CMAP":
            if laenge != 768:
                raise LstFehler("CMAP nicht 768 Bytes")
            return np.frombuffer(d[p + 8:p + 8 + 768], np.uint8).reshape(256, 3).copy()
        p += 8 + laenge + (laenge & 1)
    raise LstFehler("CMAP fehlt")


def transparent_index(pal: np.ndarray) -> int:
    """Index of the transparency colour in the palette (as libsiedler2: search the colour, else 254)."""
    treffer = np.flatnonzero((pal == TRANSPARENT).all(1))
    return int(treffer[-1]) if len(treffer) else 254


class Bild:
    """A sprite: palette indices (height × width), type, origin (nx, ny)."""

    def __init__(self, typ: int, nx: int, ny: int, indizes: np.ndarray):
        self.typ, self.nx, self.ny, self.indizes = typ, nx, ny, indizes

    @property
    def art(self) -> str:
        return {TYP_RLE: "rle", TYP_SPIELER: "player", TYP_SCHATTEN: "shadow"}[self.typ]

    def rgba(self, pal: np.ndarray) -> np.ndarray:
        """RGBA: palette colour, transparency colour → alpha 0, shadow black with alpha 0x40."""
        p = pal.copy()
        p[transparent_index(pal)] = TRANSPARENT
        rgb = p[self.indizes]
        alpha = np.where((p == TRANSPARENT).all(1)[self.indizes], 0, 255).astype(np.uint8)
        if self.typ == TYP_SCHATTEN:
            rgb = np.zeros_like(rgb)
            alpha = np.where(alpha > 0, 0x40, 0).astype(np.uint8)
        return np.dstack([rgb, alpha]).astype(np.uint8)

    def spielerfarbe(self, pal: np.ndarray) -> np.ndarray | None:
        """Greyscale: 0 no player colour, 64/128/192/255 = index 128–131 (player type only)."""
        if self.typ != TYP_SPIELER:
            return None
        i = self.indizes.astype(np.int16)
        s = np.where((i >= 128) & (i <= 131), (i - 127) * 64, 0).clip(0, 255)
        return np.where(self.rgba(pal)[..., 3] > 0, s, 0).astype(np.uint8)


def _zeile_rle(daten: bytes, pos: int, breite: int, zeile: np.ndarray, farbig: bool, grau: int, transparent: int) -> int:
    x = 0
    while x < breite:
        n = daten[pos]
        pos += 1
        if farbig:
            zeile[x:x + n] = np.frombuffer(daten[pos:pos + n], np.uint8)
            pos += n
        else:
            zeile[x:x + n] = grau
        x += n
        x += daten[pos]
        pos += 1
    if daten[pos] != 0xFF:
        raise LstFehler("Zeilenende fehlt")
    return pos + 1


def _bitmap(typ: int, d: bytes, p: int, pal: np.ndarray) -> tuple[Bild, int]:
    nx, ny, unbekannt1, breite, hoehe, unbekannt2, laenge = struct.unpack_from("<hhIHHHI", d, p)
    p += 18
    if unbekannt1 != 0 or unbekannt2 != 1:
        raise LstFehler("Bitmapkopf unbekannt")
    daten = d[p:p + laenge]
    if len(daten) != laenge:
        raise LstFehler("Archiv abgeschnitten")
    p += laenge
    transparent = transparent_index(pal)
    idx = np.full((hoehe, breite), transparent, np.uint8)
    if laenge == 0:
        return Bild(typ, nx, ny, idx), p
    if typ == TYP_SPIELER:
        starts = struct.unpack_from(f"<{hoehe}H", daten, 0)
        for y in range(hoehe):
            pos, x = starts[y], 0   # offsets count from the start of the payload including the table
            while x < breite:
                s = daten[pos]
                pos += 1
                if s < 0x40:
                    x += s
                elif s < 0x80:
                    s -= 0x40
                    idx[y, x:x + s] = np.frombuffer(daten[pos:pos + s], np.uint8)
                    pos += s
                    x += s
                elif s < 0xC0:
                    s -= 0x80
                    idx[y, x:x + s] = (daten[pos] + 128) & 0xFF
                    pos += 1
                    x += s
                else:
                    s -= 0xC0
                    idx[y, x:x + s] = daten[pos]
                    pos += 1
                    x += s
        return Bild(typ, nx, ny, idx), p
    grau = int(np.flatnonzero((pal == (255, 255, 255)).all(1))[0]) if typ == TYP_SCHATTEN else 0
    pos = hoehe * 2
    for y in range(hoehe):
        pos = _zeile_rle(daten, pos, breite, idx[y], typ == TYP_RLE, grau, transparent)
    if daten[pos] != 0xFF or pos + 1 != laenge:
        raise LstFehler("Bilddaten haben unerwartete Länge")
    return Bild(typ, nx, ny, idx), p


def archiv_lesen(pfad, pal: np.ndarray) -> list[Bild | None]:
    """All entries of a graphics archive (None for unused ones). Supports RLE, player and shadow; palettes are skipped
    (None), any other type raises LstFehler (building and map archives contain only these)."""
    d = Path(pfad).read_bytes()
    if len(d) < 6 or struct.unpack_from("<H", d, 0)[0] != 0x4E20:
        raise LstFehler("keine LST-Datei")
    anzahl = struct.unpack_from("<I", d, 2)[0]
    p, out = 6, []
    for i in range(anzahl):
        benutzt = struct.unpack_from("<h", d, p)[0]
        p += 2
        if benutzt != 1:
            out.append(None)
            continue
        typ = struct.unpack_from("<h", d, p)[0]
        p += 2
        if typ == TYP_PALETTE:   # palette inside the archive (MAP_?_Z.LST): 2 bytes, 256 × RGB, no sprite
            p += 2 + 768
            out.append(None)
            continue
        if typ not in (TYP_RLE, TYP_SPIELER, TYP_SCHATTEN):
            raise LstFehler(f"Eintrag {i}: Typ {typ} nicht unterstützt")
        try:
            b, p = _bitmap(typ, d, p, pal)
        except (struct.error, IndexError, ValueError) as e:
            raise LstFehler(f"Eintrag {i}: {e}") from e
        out.append(b)
    return out


BOB_KOERPER = 96          # body images before the overlays (ArchivItem_Bob::NUM_BODY_IMAGES)
BOB_BREITE, BOB_NX = 32, 16


def _bob_zeilen(farben: bytes, starts: tuple, ny: int, transparent: int) -> Bild:
    """Player image of a BOB: row starts absolute in the colour block, encoded like type 4 (ArchivItem_Bitmap_Player::load)."""
    idx = np.full((len(starts), BOB_BREITE), transparent, np.uint8)
    for y, pos in enumerate(starts):
        x = 0
        while x < BOB_BREITE:
            s = farben[pos]
            pos += 1
            if s < 0x40:
                x += s
            elif s < 0x80:
                s -= 0x40
                idx[y, x:x + s] = np.frombuffer(farben[pos:pos + s], np.uint8)[:max(0, BOB_BREITE - x)]
                pos += s
                x += s
            else:
                v = farben[pos] + (128 if s < 0xC0 else 0)
                s -= 0x80 if s < 0xC0 else 0xC0
                idx[y, x:x + s] = v & 0xFF
                pos += 1
                x += s
    return Bild(TYP_SPIELER, BOB_NX, ny, idx)


def bob_lesen(pfad, pal: np.ndarray) -> tuple[list[Bild | None], list[tuple[int, int]]]:
    """BOB archive -> (images by archive index: 96 bodies, then the overlays, None for unused ones;
    sprites as (overlay, ny offset)). Bit-identical to the lstpacker extraction."""
    d = Path(pfad).read_bytes()
    p = 0

    def u16():
        nonlocal p
        p += 2
        if p > len(d):
            raise LstFehler("BOB abgeschnitten")
        return struct.unpack_from("<H", d, p - 2)[0]

    def farbblock() -> bytes:
        nonlocal p
        if u16() != 0x01F5:
            raise LstFehler("BOB: Farbblock erwartet")
        n = u16()
        p += n
        if p > len(d):
            raise LstFehler("BOB abgeschnitten")
        return d[p - n:p]

    def bilddaten() -> tuple[tuple, int]:
        nonlocal p
        if u16() != 0x01F4:
            raise LstFehler("BOB: Bilddaten erwartet")
        h = d[p]
        starts = struct.unpack_from(f"<{h}H", d, p + 1)
        ny = d[p + 1 + 2 * h]
        p += 2 + 2 * h
        return starts, ny

    try:
        if u16() != 0x01F6:
            raise LstFehler("kein BOB")
        tr = transparent_index(pal)
        koerper_farben = farbblock()
        bilder: list[Bild | None] = [_bob_zeilen(koerper_farben, *bilddaten(), tr) for _ in range(BOB_KOERPER)]
        richtungen = [farbblock() for _ in range(6)]
        daten = [bilddaten() for _ in range(u16())]
        n = u16()
        sprites = [struct.unpack_from("<Hh", d, p + 4 * i) for i in range(n)]
        if p + 4 * n > len(d):
            raise LstFehler("BOB abgeschnitten")
        bilder += [None] * len(daten)
        for i, (ov, _) in enumerate(sprites):
            if ov >= len(daten):
                raise LstFehler(f"BOB: Sprite {i} zeigt auf Überlagerung {ov}")
            if bilder[BOB_KOERPER + ov] is None:
                bilder[BOB_KOERPER + ov] = _bob_zeilen(richtungen[i % 6], *daten[ov], tr)
    except (struct.error, IndexError) as e:
        raise LstFehler(f"BOB beschädigt: {e}") from e
    return bilder, sprites


def als_png(b: Bild, pal: np.ndarray, ziel: Path) -> Path:
    Image.fromarray(b.rgba(pal), "RGBA").save(ziel)
    return ziel
