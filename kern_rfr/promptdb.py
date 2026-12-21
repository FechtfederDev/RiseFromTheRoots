"""Prompt database of the package (data without pixels, redistributable): templates, rules and one description per building.

Layout: <ordner>/vorlagen.json and <ordner>/gebaeude/<name>.json (field `beschreibung`). The folder comes from the
library (`config.promptdb`, else `<bibliothek>/promptdb`). Read-only; validation rules live in pruefung.py."""
import json
from pathlib import Path

from kern_rfr import bibliothek, pruefung


class PromptDbFehler(RuntimeError):
    pass


def ordner(w: Path | None = None) -> Path:
    c = bibliothek.config(w).get("promptdb")
    return Path(c) if c else bibliothek.pfade(w)["wurzel"] / "promptdb"


def kopf(o: Path) -> dict:
    try:
        return json.loads((o / "vorlagen.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise PromptDbFehler(f"Keine Beschreibungsdatenbank in {o} (vorlagen.json fehlt); `--promptdb ORDNER` angeben") from None


def _feld(o: Path, feld: str) -> dict[str, str]:
    d = o / "gebaeude"
    out = {}
    for f in sorted(d.glob("*.json")) if d.is_dir() else []:
        try:
            out[f.stem] = json.loads(f.read_text(encoding="utf-8"))[feld]
        except (OSError, ValueError, KeyError):
            continue
    return out


def beschreibungen(o: Path) -> dict[str, str]:
    return _feld(o, "beschreibung")


def gruppen(o: Path) -> dict[str, str]:
    """Object of each building: gebaeude/<nation>/<season>/<type>/<state>."""
    return _feld(o, "gruppe")


def vorlagen(o: Path, modell_ids: tuple[str, ...] | None = None) -> list[str]:
    return [v for v, x in kopf(o)["vorlagen"].items() if modell_ids is None or x.get("modell") in modell_ids]


def prompt_bauen(o: Path, text: str, vorlage: str) -> str:
    """Final prompt: apply the template rules to the fixed wording, then insert the description."""
    k = kopf(o)
    v = k["vorlagen"][vorlage]
    t = v["text"]
    for r in v.get("regeln", ["windowless"]):
        regel = k["regeln"][r]
        if regel.get("modelle") and v["modell"] not in regel["modelle"]:
            continue
        if regel["wenn_enthaelt"] in text:
            for alt, neu in regel["ersetze"]:
                t = t.replace(alt, neu)
    return t.format(beschreibung=text)


def pruefen(o: Path, text: str, vorlage: str) -> dict:
    """{fehler, prompt, woerter} for the UI."""
    k = kopf(o)
    feste = [x for v in k["vorlagen"].values() for x in pruefung.saetze(str(v.get("text", "")))]
    fehler = pruefung.beschreibung_pruefen(text.strip(), feste)
    try:
        p = prompt_bauen(o, text.strip(), vorlage)
    except KeyError:
        return {"fehler": [*fehler, f"Vorlage {vorlage!r} unbekannt"], "prompt": "", "woerter": 0}
    return {"fehler": fehler, "prompt": p, "woerter": len(p.split())}
