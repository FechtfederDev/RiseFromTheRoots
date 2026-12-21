"""Pre-passes of a recipe entry: the result of an earlier pass is layered onto the model input of the next.

An entry carries its own pre-passes, so each building stays a single line:

    "vorlaeufe": [{"lauf": "s7", "modell", "vorlage", "beschreibung", "seed", "verfahren", check values …}, …],
    "ebene": {"lauf": "s7", "skalierung": 4, "volksfarbe": {"fassung", "parameter", "profil"}}

`vorlaeufe` are computed in order. A pre-pass may itself have an `ebene` referring to an earlier one. `ebene_bauen`
turns a result into the layer: optional nation colour correction (statistics only), area average to original ×
skalierung, and pixels equal to the original (within `GLEICH` levels) become transparent. Alignment, keying and
recolouring still measure against the original."""
import re

import numpy as np
from PIL import Image

from .backend.comfyui import VERGROESSERUNG

LAUF = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")
MAX_VORLAEUFE = 4
GLEICH = 2          # channel distance up to which a pixel counts as unchanged
VOLKSFARBE = {"fassung", "parameter", "profil"}
MAX_ZAHLEN = 4000   # numbers in the colour profile (about 700 today): too few to encode an image
WORT = re.compile(r"^[a-z0-9_]{1,24}$")


def _zahlen(x) -> int:
    """Count of numbers in nested objects and lists; ValueError for anything other than numbers or short words."""
    if x is None or isinstance(x, bool):
        return 0
    if isinstance(x, (int, float)):
        if not abs(x) < 1000 or round(x, 3) != x:
            raise ValueError("Zahl mit höchstens drei Nachkommastellen erwartet")
        return 1
    if isinstance(x, str):
        if not WORT.match(x):
            raise ValueError("kurzes Wort erwartet")
        return 0
    if isinstance(x, dict):
        for k in x:
            _zahlen(str(k))
        return sum(_zahlen(v) for v in x.values())
    if isinstance(x, list):
        return sum(_zahlen(v) for v in x)
    raise ValueError("nur Zahlen erlaubt")


def _ebene_pruefen(wer: str, eb) -> None:
    if not isinstance(eb, dict) or not {"lauf", "skalierung"} <= set(eb) or set(eb) - {"lauf", "skalierung", "volksfarbe"}:
        raise ValueError(f"{wer}: Feld ebene braucht lauf und skalierung (wahlweise volksfarbe)")
    if isinstance(eb["skalierung"], bool) or eb["skalierung"] != VERGROESSERUNG:
        raise ValueError(f"{wer}: skalierung {eb['skalierung']!r}, der Modelleingang ist Original × {VERGROESSERUNG}")
    if "volksfarbe" in eb:
        vf = eb["volksfarbe"]
        if not isinstance(vf, dict) or set(vf) != VOLKSFARBE or not isinstance(vf["parameter"], dict) or not isinstance(vf["profil"], dict):
            raise ValueError(f"{wer}: Feld ebene.volksfarbe braucht genau {', '.join(sorted(VOLKSFARBE))}")
        try:
            n = _zahlen(vf)
        except ValueError as ex:
            raise ValueError(f"{wer}: Feld ebene.volksfarbe: {ex}") from None
        if n > MAX_ZAHLEN:
            raise ValueError(f"{wer}: Feld ebene.volksfarbe hat {n} Zahlen, höchstens {MAX_ZAHLEN}")


def pruefen(e: dict) -> None:
    """Validate structure and order of the pre-passes of `e`; ValueError with a readable message for a duplicate or
    invalid name, missing pre-pass, cycle, wrong order, or unused pre-pass. Per-pass fields are checked by rezept._pruefen."""
    wer, vs = str(e.get("gebaeude")), e.get("vorlaeufe", [])
    if not isinstance(vs, list) or len(vs) > MAX_VORLAEUFE or ("vorlaeufe" in e and not vs):
        raise ValueError(f"{wer}: vorlaeufe ist eine Liste mit 1 bis {MAX_VORLAEUFE} Läufen")
    namen = [v.get("lauf") if isinstance(v, dict) else None for v in vs]
    for n in namen:
        if not isinstance(n, str) or not LAUF.match(n):
            raise ValueError(f"{wer}: Vorlauf mit ungültigem Namen {n!r}")
    if len(set(namen)) != len(namen):
        raise ValueError(f"{wer}: zwei Vorläufe mit demselben Namen")
    nach = {}
    for i, x in enumerate([*vs, e]):
        eigener = f"{wer}, Vorlauf {namen[i]}" if i < len(vs) else wer
        if "ebene" not in x:
            continue
        _ebene_pruefen(eigener, x["ebene"])
        ziel = x["ebene"]["lauf"]
        if ziel not in namen:
            raise ValueError(f"{eigener}: Vorlauf {ziel!r} fehlt im Rezept (vorhanden: {', '.join(namen) or 'keiner'})")
        nach[namen[i] if i < len(vs) else ""] = ziel
    for start in nach:
        weg, n = [start], nach[start]
        while n in nach and n not in weg:
            weg.append(n)
            n = nach[n]
        if n in weg:
            raise ValueError(f"{wer}: Vorläufe im Kreis ({' → '.join([*weg[weg.index(n):], n])})")
    for n, ziel in nach.items():
        if n and namen.index(ziel) > namen.index(n):
            raise ValueError(f"{wer}: falsche Reihenfolge, Vorlauf {ziel} muss vor {n} stehen")
    ohne = [n for n in namen if n not in nach.values()]
    if ohne:
        raise ValueError(f"{wer}: Vorlauf {', '.join(ohne)} wird von keiner Ebene benutzt")


def ebene_bauen(original: Image.Image, ergebnis: Image.Image, eb: dict) -> Image.Image:
    """Result of a pre-pass (RGBA, original × factor) → layer for the model input (RGBA, original × skalierung)."""
    from . import sommer
    o = np.asarray(original.convert("RGBA"))
    f = int(eb["skalierung"])
    ziel = (o.shape[1] * f, o.shape[0] * f)
    e = np.asarray(ergebnis.convert("RGBA"))
    if eb.get("volksfarbe"):
        e = sommer.volksfarbe_anwenden(e, o, eb["volksfarbe"])
    e = np.array(sommer.flaeche_runter(e, *ziel))
    ref = np.asarray(Image.fromarray(o, "RGBA").resize(ziel, Image.NEAREST), np.int16)
    gleich = (np.abs(e.astype(np.int16) - ref) <= GLEICH).all(-1) & (ref[..., 3] > 0)
    e[gleich | (e[..., 3] == 0)] = 0
    return Image.fromarray(e, "RGBA")
