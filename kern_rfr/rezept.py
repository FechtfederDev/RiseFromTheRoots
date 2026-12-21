"""Recipes: export and import as a text file, plus the history of runs in the library.

Format `rfr-rezept` version 1: JSON lines (UTF-8). Line 1 is the head, each further line one entry per image, with
sorted keys so that diffs stay readable line by line. An entry contains only text and numbers (building, model,
template, description, seed, post-processing, checksum of the result), no pixels and nothing from the original game
data. Import rejects files with unknown keys or overlong values.
History: `<bibliothek>/verlauf/<auftrag>.json`, one run per file."""
import hashlib
import json
import re
import time
from pathlib import Path

FORMAT = "rfr-rezept"
VERSION = 1
ERLAUBT = {"gebaeude", "modell", "vorlage", "beschreibung", "seed", "nachbearbeitung", "ergebnis_sha256", "zeit",
           # stage `erzeugen` (kern_rfr/erzeugen.py): method, check values of prompt, model files and pixels
           "verfahren", "prompt_sha256", "modell_hash", "ergebnis_pixel_sha256",
           # acceptance without reference image (kern_rfr/abnahme.py): nine numbers over the whole image, no spatial data
           "kennzahlen",
           # result of an earlier pass as a layer on the model input (kern_rfr/vorlauf.py)
           "vorlaeufe", "ebene"}
HEX64 = re.compile(r"^[0-9a-f]{64}$")
MODELL_HASH = re.compile(r"^(unet|clip|vae)=[0-9a-f]{64}(;(unet|clip|vae)=[0-9a-f]{64})*$")
PFLICHT = {"gebaeude", "modell", "vorlage", "beschreibung", "seed"}
MAX_TEXT = 4000   # as pruefung.LANG; an entry is text, not an image
VERFAHREN = "flux2klein-edit-1"   # stage erzeugen: input, graph, post-processing (kern_rfr/erzeugen.py)
NACHBEARBEITUNG = "key4"   # magenta chroma key with silhouette protection (nachbearbeitung.key_bild)


class RezeptFehler(ValueError):
    pass


def datei_sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


# ---------------------------------------------------------------- History

def verlauf_schreiben(verlauf: Path, auftrag: dict, ergebnisse: list[dict], werkbank: Path | None = None) -> Path:
    """Record a run: job data (without paths) and per seed the checksum of the result image (if present)."""
    verlauf.mkdir(parents=True, exist_ok=True)
    res = []
    for e in ergebnisse:
        sha = psha = ""
        if werkbank is not None and e.get("nb"):
            f = werkbank / "jobs" / auftrag["id"] / e["nb"]
            sha = datei_sha256(f) if f.is_file() else ""
            if sha:
                from PIL import Image
                from kern_rfr import erzeugen
                try:
                    psha = erzeugen.pixel_sha256(Image.open(f))
                except OSError:   # no image (pixel check value omitted, the file checksum remains)
                    psha = ""
        res.append({"seed": e["seed"], "sha256": sha, "pixel_sha256": psha, "fehler": e.get("fehler", ""), "behalten": False})
    d = {"id": auftrag["id"], "gebaeude": auftrag["gebaeude"], "modell": auftrag["modell"], "vorlage": auftrag["vorlage"],
         "beschreibung": auftrag["beschreibung"], "zeit": auftrag.get("zeit", ""), "nachbearbeitung": NACHBEARBEITUNG,
         "ergebnisse": res}
    if auftrag.get("prompt"):
        from kern_rfr import erzeugen
        d["prompt_sha256"] = erzeugen.text_sha256(auftrag["prompt"])
    p = verlauf / f"{auftrag['id']}.json"
    if p.is_file():   # rewriting (e.g. after the run) keeps the 'behalten' flag
        alt = {e["seed"]: e for e in json.loads(p.read_text(encoding="utf-8")).get("ergebnisse", [])}
        for e in res:
            e["behalten"] = bool(alt.get(e["seed"], {}).get("behalten"))
    p.write_text(json.dumps(d, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return p


def verlauf_lesen(verlauf: Path) -> list[dict]:
    out = []
    for p in sorted(verlauf.glob("*.json")) if verlauf.is_dir() else []:
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            continue
        if isinstance(d, dict) and "gebaeude" in d:
            out.append(d)
    return sorted(out, key=lambda d: (d.get("zeit", ""), d["id"]))


def behalten_setzen(verlauf: Path, auftrag_id: str, seed: int, wert: bool = True) -> dict:
    p = verlauf / f"{auftrag_id}.json"
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise RezeptFehler(f"Lauf {auftrag_id} nicht im Verlauf") from None
    for e in d["ergebnisse"]:
        if e["seed"] == seed:
            e["behalten"] = wert
            p.write_text(json.dumps(d, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
            return d
    raise RezeptFehler(f"Seed {seed} nicht in Lauf {auftrag_id}")


# ---------------------------------------------------------------- Export / Import

def eintraege(laeufe: list[dict], nur_behalten: bool = True) -> list[dict]:
    """Entries from the history: per building the most recent kept seed (without `nur_behalten` every seed without error)."""
    je: dict[str, list[dict]] = {}
    for d in laeufe:
        for e in d["ergebnisse"]:
            if e.get("fehler") or (nur_behalten and not e.get("behalten")):
                continue
            x = {"gebaeude": d["gebaeude"], "modell": d["modell"], "vorlage": d["vorlage"],
                 "beschreibung": d["beschreibung"], "seed": int(e["seed"]),
                 "nachbearbeitung": d.get("nachbearbeitung", NACHBEARBEITUNG), "zeit": d.get("zeit", "")}
            if e.get("sha256"):
                x["ergebnis_sha256"] = e["sha256"]
            if e.get("pixel_sha256") and d.get("prompt_sha256"):   # stage erzeugen (kern_rfr/erzeugen.py)
                x |= {"verfahren": VERFAHREN, "prompt_sha256": d["prompt_sha256"],
                      "ergebnis_pixel_sha256": e["pixel_sha256"]}
            je.setdefault(d["gebaeude"], []).append(x)
    if nur_behalten:
        return [v[-1] for _, v in sorted(je.items())]
    return [x for _, v in sorted(je.items()) for x in v]


def text_bauen(eintrag_liste: list[dict], erzeugt: str | None = None) -> str:
    kopf = {"format": FORMAT, "version": VERSION, "erzeugt": erzeugt or time.strftime("%Y-%m-%dT%H:%M:%S"),
            "eintraege": len(eintrag_liste)}
    zeilen = [json.dumps(kopf, sort_keys=True, ensure_ascii=False)]
    zeilen += [json.dumps(_pruefen(e), sort_keys=True, ensure_ascii=False) for e in eintrag_liste]
    return "\n".join(zeilen) + "\n"


def exportieren(verlauf: Path, ziel: Path, nur_behalten: bool = True, erzeugt: str | None = None) -> list[dict]:
    es = eintraege(verlauf_lesen(verlauf), nur_behalten)
    ziel.parent.mkdir(parents=True, exist_ok=True)
    ziel.write_text(text_bauen(es, erzeugt), encoding="utf-8")
    return es


def eintrag_exportieren(verlauf: Path, gebaeude: str, ziel: Path, erzeugt: str | None = None) -> dict:
    """One recipe entry (most recent kept seed of the building) as a separate text file in `rfr-rezept` format: head
    plus exactly one line, no pixels. Can be merged into `deploy/pakete/<paket>/erzeugen.rfr` with `einreihen`."""
    es = [e for e in eintraege(verlauf_lesen(verlauf)) if e["gebaeude"] == gebaeude]
    if not es:
        raise RezeptFehler(f"{gebaeude}: kein behaltenes Ergebnis im Verlauf (erst „Behalten“ oder „Ersetzen“)")
    ziel.parent.mkdir(parents=True, exist_ok=True)
    ziel.write_text(text_bauen(es, erzeugt), encoding="utf-8")
    return es[0]


def einreihen(basis: str, neu: str) -> str:
    """Merge the entries of recipe file `neu` into the text of `basis`: the same building is replaced, others inserted,
    lines sorted by building (as in deploy/pakete/<paket>/erzeugen.rfr), head with updated count and the date of
    `basis`. Both texts are fully validated; without a base (empty text) a new file is created."""
    alt = lesen(basis) if basis.strip() else []
    je = {e["gebaeude"]: e for e in alt}
    je.update({e["gebaeude"]: e for e in lesen(neu)})
    erzeugt = json.loads(basis.splitlines()[0]).get("erzeugt") if basis.strip() else None
    return text_bauen([je[k] for k in sorted(je)], erzeugt)


def _kennzahlen_pruefen(k) -> None:
    """Exactly the keys of abnahme.KENNZAHLEN, each a finite number with at most three decimals, so that neither an
    image nor a preview fits into a recipe."""
    from .abnahme import KENNZAHLEN
    if not isinstance(k, dict) or set(k) != set(KENNZAHLEN):
        raise RezeptFehler(f"Feld kennzahlen: genau {', '.join(KENNZAHLEN)} erwartet")
    for n, v in k.items():
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not abs(v) < 1000 or round(v, 3) != v:
            raise RezeptFehler(f"Feld kennzahlen.{n}: Zahl mit höchstens drei Nachkommastellen erwartet")


def _pruefen(e: dict) -> dict:
    if not isinstance(e, dict):
        raise RezeptFehler("Eintrag ist kein Objekt")
    fremd = set(e) - ERLAUBT
    if fremd:
        raise RezeptFehler(f"Eintrag mit fremden Feldern {sorted(fremd)} (ein Rezept enthält nur Text und Zahlen)")
    fehlt = PFLICHT - set(e)
    if fehlt:
        raise RezeptFehler(f"Eintrag ohne {sorted(fehlt)}")
    if isinstance(e["seed"], bool) or not isinstance(e["seed"], int):
        raise RezeptFehler("seed ist keine Zahl")
    for k, v in e.items():
        if k not in ("seed", "kennzahlen", "vorlaeufe", "ebene") and (not isinstance(v, str) or len(v) > MAX_TEXT):
            raise RezeptFehler(f"Feld {k}: Text erwartet, höchstens {MAX_TEXT} Zeichen")
    for k in ("prompt_sha256", "ergebnis_pixel_sha256", "ergebnis_sha256"):
        if k in e and not HEX64.match(e[k]):
            raise RezeptFehler(f"Feld {k}: keine SHA-256-Prüfsumme")
    if "kennzahlen" in e:
        _kennzahlen_pruefen(e["kennzahlen"])
    if "modell_hash" in e and not MODELL_HASH.match(e["modell_hash"]):
        raise RezeptFehler("Feld modell_hash: erwartet unet=…;clip=…;vae=… mit SHA-256")
    if "verfahren" in e and not {"prompt_sha256", "ergebnis_pixel_sha256"} <= set(e):
        raise RezeptFehler("Stufe erzeugen braucht prompt_sha256 und ergebnis_pixel_sha256")
    if "/" in e["gebaeude"] or "\\" in e["gebaeude"] or e["gebaeude"] in ("", ".", ".."):
        raise RezeptFehler("gebaeude ist kein Name")
    if "vorlaeufe" in e or "ebene" in e:
        _vorlaeufe_pruefen(e)
    return e


def _vorlaeufe_pruefen(e: dict) -> None:
    """Order and references (vorlauf.pruefen), plus each pre-pass validated like an entry of stage `erzeugen`."""
    from . import vorlauf
    try:
        vorlauf.pruefen(e)
    except ValueError as ex:
        raise RezeptFehler(str(ex)) from None
    for v in e.get("vorlaeufe", []):
        wer = f"{e['gebaeude']}, Vorlauf {v['lauf']}"
        if {"gebaeude", "vorlaeufe"} & set(v):
            raise RezeptFehler(f"{wer}: gebaeude und vorlaeufe stehen nur am Eintrag")
        if "verfahren" not in v:
            raise RezeptFehler(f"{wer}: ohne verfahren nicht nachrechenbar")
        try:
            _pruefen({"gebaeude": e["gebaeude"], **{k: w for k, w in v.items() if k not in ("lauf", "ebene")}})
        except RezeptFehler as ex:
            raise RezeptFehler(f"{wer}: {ex}") from None


def lesen(text: str) -> list[dict]:
    zeilen = [z for z in text.splitlines() if z.strip()]
    if not zeilen:
        raise RezeptFehler("leere Datei")
    try:
        kopf = json.loads(zeilen[0])
        es = [json.loads(z) for z in zeilen[1:]]
    except ValueError as ex:
        raise RezeptFehler(f"keine JSON-Zeilen: {ex}") from None
    if not isinstance(kopf, dict) or kopf.get("format") != FORMAT:
        raise RezeptFehler("kein rfr-Rezept (Kopfzeile fehlt)")
    if kopf.get("version") != VERSION:
        raise RezeptFehler(f"Version {kopf.get('version')} unbekannt")
    if kopf.get("eintraege") != len(es):
        raise RezeptFehler(f"Kopf nennt {kopf.get('eintraege')} Einträge, Datei hat {len(es)}")
    return [_pruefen(e) for e in es]


def importieren(quelle: Path, rezepte: Path) -> list[dict]:
    """Validate a recipe file and store it in `rezepte/` of the library (source name, never overwriting: -2, -3 …)."""
    es = lesen(quelle.read_text(encoding="utf-8"))
    rezepte.mkdir(parents=True, exist_ok=True)
    ziel = rezepte / quelle.name
    n = 2
    while ziel.exists():
        ziel = rezepte / f"{quelle.stem}-{n}{quelle.suffix}"
        n += 1
    ziel.write_text(text_bauen(es, json.loads(quelle.read_text(encoding="utf-8").splitlines()[0]).get("erzeugt")), encoding="utf-8")
    return es


def hochladen(datei: Path) -> None:
    """Upload interface, intentionally a no-op for now. Format: the text file from `exportieren`, as the attachment of
    an HTTPS POST request. Consent and privacy (descriptions are user-written text) must be settled first; until then
    the converter offers only "export recipe"."""
    raise NotImplementedError("Rezept-Upload ist noch nicht verfügbar")
