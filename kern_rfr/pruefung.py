"""Validation of a description before submission (pure function, no side effects, no promptdb access).

The caller passes in the fixed sentences of the templates (from the promptdb)."""
import re

LANG = 4000   # beyond this length a text is no longer a description
# German wording, value judgements and quotes do not belong in a description (model-neutral, English, factual)
WERTUNG = re.compile(r"\b(nok|scheiße|mopht|morpht|verwaschen|unscharf)\b|[„“]", re.IGNORECASE)
UNERWUENSCHT = re.compile(r"[äöüÄÖÜß]|" + WERTUNG.pattern, re.IGNORECASE)
# Negations: FLUX handles them poorly, and naming an unwanted motif tends to invite it
VERBOT = re.compile(r"\b(no|not|never|without|don't|do not|nor|none|neither|nothing)\b", re.I)


def saetze(vorlagentext: str) -> list[str]:
    """Fixed sentences of a template (without the placeholder), long enough not to appear in a description by chance."""
    return [s.strip() for s in re.split(r"(?<=\.)\s", vorlagentext) if "{beschreibung}" not in s and len(s.strip()) > 20]


def beschreibung_pruefen(text: str, feste_saetze: list[str] | tuple = ()) -> list[str]:
    """List of errors (empty = valid): empty, too long, curly braces, German or judgemental wording, fixed template
    wording, negation."""
    fehler = []
    t = text.strip()
    if not t:
        fehler.append("Beschreibung ist leer")
    if len(t) > LANG:
        fehler.append(f"Beschreibung zu lang ({len(t)} > {LANG} Zeichen)")
    if "{" in t or "}" in t:
        fehler.append("geschweifte Klammern sind nicht erlaubt")
    if m := UNERWUENSCHT.search(t):
        fehler.append(f"Deutsches oder Wertung ({m.group(0)!r}): englisch und sachlich fassen")
    if s := next((s for s in feste_saetze if s in t), None):
        fehler.append(f"enthält festen Wortlaut der Vorlage ({s[:40]}…)")
    if neg := sorted({m.lower() for m in VERBOT.findall(t)}):
        fehler.append(f"Verneinung ({', '.join(neg)}): FLUX versteht sie schlecht, das Verbotene wird eher gemalt. "
                      f"Positiv beschreiben, was zu sehen ist")
    return fehler


def ergebnis_pruefen(bild, original_groesse: tuple[int, int], faktor: int | None = None,
                     chroma_max: float = 0.002, deckung: tuple[float, float] = (0.05, 0.98)) -> list[str]:
    """Validation of the result image (on failure the original is kept): size = original × integer factor, RGBA,
    plausible share of opaque pixels (not empty, not fully opaque = keying failed), no chroma key residue."""
    from .nachbearbeitung import chroma_reste
    fehler = []
    if bild.mode != "RGBA":
        return [f"Bild ist {bild.mode}, erwartet RGBA (Transparenz fehlt)"]
    ow, oh = original_groesse
    f = bild.width / ow
    if faktor is not None and (bild.width, bild.height) != (ow * faktor, oh * faktor):
        fehler.append(f"Größe {bild.size} statt {(ow * faktor, oh * faktor)}")
    elif f != int(f) or bild.height != oh * int(f):
        fehler.append(f"Größe {bild.size} ist kein ganzzahliges Vielfaches von {(ow, oh)}")
    a = bild.getchannel("A")
    anteil = sum(1 for v in a.getdata() if v >= 128) / (bild.width * bild.height)
    if not deckung[0] <= anteil <= deckung[1]:
        fehler.append(f"Deckung {anteil:.2f} außerhalb {deckung}: Freistellen misslungen")
    if (c := chroma_reste(bild)) > chroma_max:
        fehler.append(f"Magenta-Reste {c:.4f} über {chroma_max}")
    return fehler
