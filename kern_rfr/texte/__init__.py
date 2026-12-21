"""Bilingual UI strings (German, English) for the setup and the converter.

One flat file per language in this folder, `de.json` and `en.json`, with keys `bereich.name` and placeholders `{name}`.
German is the primary language and the fallback: a key missing in the selected language falls back to German, then to
the key itself. The language comes from `--sprache`, else `RFR_SPRACHE`, else the system locale (`de…` selects German,
anything else English)."""
import contextlib
import json
import locale
import os
from pathlib import Path

ORDNER = Path(__file__).parent
SPRACHEN = ("de", "en")
RUECKFALL = "de"


_CACHE: dict[str, dict[str, str]] = {}


def laden(sprache: str) -> dict[str, str]:
    if sprache not in _CACHE:
        _CACHE[sprache] = json.loads((ORDNER / f"{sprache}.json").read_text(encoding="utf-8"))
    return _CACHE[sprache]


def pruefen(sprache: str | None) -> str:
    s = (sprache or "").strip().lower()[:2]
    return s if s in SPRACHEN else ""


def erkennen(vorgabe: str | None = None) -> str:
    """Select the language: explicit choice (`--sprache`), `RFR_SPRACHE`, system locale; otherwise English."""
    for q in (vorgabe, os.environ.get("RFR_SPRACHE")):
        if pruefen(q):
            return pruefen(q)
    for q in (os.environ.get("LC_ALL"), os.environ.get("LC_MESSAGES"), os.environ.get("LANG"), _locale()):
        if q and q not in ("C", "POSIX") and not q.startswith(("C.", "POSIX")):
            return "de" if q.lower().startswith("de") else "en"
    return "en"


def _locale() -> str:
    try:
        return locale.getlocale()[0] or ""
    except ValueError:
        return ""


def alle(sprache: str) -> dict[str, str]:
    """All strings of a language, gaps filled from German (for the UI)."""
    return {**laden(RUECKFALL), **(laden(sprache) if sprache != RUECKFALL else {})}


def t(schluessel: str, sprache: str = RUECKFALL, **werte) -> str:
    text = laden(sprache).get(schluessel) or laden(RUECKFALL).get(schluessel) or schluessel
    return text.format(**werte) if werte else text


_gilt: str | None = None   # process language for output without an explicit language argument (command line, messages from the core)


def gesetzt() -> str | None:
    """Language selected via `setzen`, None if none was selected."""
    return _gilt


def aktuell() -> str:
    return _gilt or RUECKFALL


def setzen(sprache: str | None) -> str | None:
    """Set the process language (None = no choice, i.e. German). Returns the previous choice."""
    global _gilt
    vorher, _gilt = _gilt, pruefen(sprache) or None
    return vorher


@contextlib.contextmanager
def sprache_gilt(sprache: str):
    """`setzen` for the duration of a block (one setup run); the previous choice is restored afterwards."""
    vorher = setzen(sprache)
    try:
        yield aktuell()
    finally:
        setzen(vorher)


def m(schluessel: str, **werte) -> str:
    """Message in the process language (`setzen`), for command-line output and messages from the core."""
    return t(schluessel, aktuell(), **werte)


def seite(sprache: str, wechselbar: bool = True) -> dict:
    """Response of `/api/texte` for the UI (JS: `kern_rfr/oberflaeche/werkbank/texte.js`)."""
    return {"texte": alle(sprache), "sprache": sprache, "wechselbar": wechselbar}


def aus_argumenten(argv: list[str] | None = None) -> str | None:
    """Read `--sprache X` or `--sprache=X` from the command line ahead of parsing (help texts need the language)."""
    import sys
    a = sys.argv[1:] if argv is None else argv
    for i, x in enumerate(a):
        if x.startswith("--sprache="):
            return x.split("=", 1)[1]
        if x == "--sprache" and i + 1 < len(a):
            return a[i + 1]
    return None
