"""Display images for the UI: original and result at the same size, game resolution ×k, on a grass background."""
import io
from pathlib import Path

from PIL import Image

GRAS = (110, 150, 70, 255)
KANTE = 480   # longest side of the display image in px


def spielaufloesung(master: Image.Image, o: Image.Image) -> Image.Image:
    return master.convert("RGBa").resize((o.width * 4, o.height * 4), Image.BOX).convert("RGBA")


def auf_gras(bild: Image.Image, groesse: tuple[int, int], filt) -> Image.Image:
    lw = Image.new("RGBA", groesse, GRAS)
    lw.alpha_composite(bild.convert("RGBA").resize(groesse, filt))
    return lw.convert("RGB")


def anzeige(original: str | Path, quelle: str | Path | None) -> Image.Image:
    """Original (quelle None, NEAREST) or a result (LANCZOS), both at the same size on grass."""
    o = Image.open(original).convert("RGBA")
    k = max(4, round(KANTE / max(o.width, o.height)))
    gr = (o.width * k, o.height * k)
    if quelle is None:
        return auf_gras(o, gr, Image.NEAREST)
    with Image.open(quelle) as m:
        return auf_gras(spielaufloesung(m, o), gr, Image.LANCZOS)


def png(bild: Image.Image) -> bytes:
    b = io.BytesIO()
    bild.save(b, "PNG")
    return b.getvalue()
