"""Recipe stage `erzeugen`: the core regenerates an image locally from a recipe entry.

The entry (kern_rfr/rezept.py, text and numbers only) names model, template, description, seed, post-processing and the
check values: `prompt_sha256` (the prompt built from template and description must be reproduced exactly),
`modell_hash` (model files), `ergebnis_pixel_sha256` (RGBA pixels of the result, independent of the PNG encoder).
If the entry has pre-passes, `nachrechnen` computes them first and layers their result onto the input (vorlauf.py).
`nachrechnen` builds the prompt from the prompt database, runs the backend (job sequence of the core: seed, raw image,
structural alignment, key, recolouring) and compares the result with the check value. Different GPUs, drivers and CPUs
do not reproduce pixels exactly; without pixel equality `abnahme.beurteilen` decides based on the local original and
the entry's `kennzahlen`. With a reference image (parameter `referenz`, development only) `abweichung` measures the
pixel distance and `innerhalb_toleranz` decides."""
import hashlib
import json
import time
from pathlib import Path

import numpy as np
from PIL import Image

from . import abnahme, promptdb, texte, vorlauf
from . import auftrag as ka
from .backend import comfyui
from .rezept import VERFAHREN

# VERFAHREN: input ×4 Lanczos on magenta, graph comfyui.graph_flux2klein, 4 steps, cfg 1, Euler, post-processing
# nachbearbeitung.bearbeiten (align, key, deep recolouring)
VORLAGE_MODELL = {"flux2klein-key4": "flux2klein"}
# Tolerance against a reference image: bit-identical, or PSNR (RGBA) at least PSNR_MIN and at most ANTEIL_MAX of the
# pixels with a channel distance above SCHWELLE. A 1-pixel shift of the building is far outside these limits.
PSNR_MIN = 38.0
ANTEIL_MAX = 0.02
SCHWELLE = 8


def pixel_sha256(bild: Image.Image) -> str:
    """Checksum of the RGBA pixels (size plus raw bytes)."""
    a = np.asarray(bild.convert("RGBA"))
    return hashlib.sha256(f"{a.shape[1]}x{a.shape[0]}:".encode() + a.tobytes()).hexdigest()


def text_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def eintrag_sha256(e: dict) -> str:
    """Checksum of a recipe entry (sorted keys). A changed seed, description, model or check value invalidates an
    earlier result (for resuming). `kennzahlen` are excluded: they describe the same image, and remeasured metrics must
    not trigger hours of recomputation."""
    def ohne(x: dict) -> dict:
        return {k: v for k, v in x.items() if k != "kennzahlen"}
    d = ohne(e)
    if "vorlaeufe" in d:
        d["vorlaeufe"] = [ohne(v) for v in d["vorlaeufe"]]
    return text_sha256(json.dumps(d, sort_keys=True, ensure_ascii=False))


def schon_fertig(e: dict, frueher: dict | None, bild: Path) -> bool:
    """Resume check: the entry `frueher` from `paket.json` passed validation, belongs to exactly this recipe entry
    (`eintrag_sha256`) and the image in the package still has the same pixels (`ergebnis_pixel_sha256`). A missing,
    partially written or corrupt image, or any mismatch, triggers recomputation."""
    if not frueher or not frueher.get("innerhalb_toleranz") or frueher.get("eintrag_sha256") != eintrag_sha256(e) \
            or not frueher.get("ergebnis_pixel_sha256"):
        return False
    try:
        with Image.open(bild) as im:
            return pixel_sha256(im) == frueher["ergebnis_pixel_sha256"]
    except Exception:  # noqa: BLE001 – missing, truncated or not a PNG: recompute
        return False


def datei_sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for block in iter(lambda: f.read(1 << 22), b""):
            h.update(block)
    return h.hexdigest()


def modell_hash(comfy_ordner) -> str:
    """Text `unet=<sha256>;clip=<sha256>;vae=<sha256>` of the three model files (empty if one is missing)."""
    teile = []
    for k, p in comfyui.modell_pfade(comfy_ordner).items():
        if not p.is_file():
            return ""
        teile.append(f"{k}={datei_sha256(p)}")
    return ";".join(teile)


def eintrag_bauen(gebaeude: str, vorlage: str, beschreibung: str, prompt: str, seed: int, ergebnis: Image.Image,
                  mhash: str = "", zeit: str = "", original: Image.Image | None = None) -> dict:
    """Recipe entry with stage `erzeugen` (text and numbers only; matches rezept.ERLAUBT). With `original`, includes the
    acceptance metrics; without them the setup checks only against the original."""
    e = {"gebaeude": gebaeude, "modell": VORLAGE_MODELL.get(vorlage, "flux2klein"), "vorlage": vorlage,
         "beschreibung": beschreibung, "seed": int(seed), "nachbearbeitung": "key4", "verfahren": VERFAHREN,
         "prompt_sha256": text_sha256(prompt), "ergebnis_pixel_sha256": pixel_sha256(ergebnis)}
    if mhash:
        e["modell_hash"] = mhash
    if zeit:
        e["zeit"] = zeit
    if original is not None:
        e["kennzahlen"] = abnahme.kennzahlen(ergebnis, original)
    return e


def abweichung(neu: Image.Image, ref: Image.Image) -> dict:
    """Pixel comparison of two RGBA images: bit-identical, size, share of differing pixels, maximum and mean channel
    distance, PSNR (dB, 100 = identical), alpha deviation."""
    a = np.asarray(neu.convert("RGBA"), np.int16)
    b = np.asarray(ref.convert("RGBA"), np.int16)
    if a.shape != b.shape:
        return {"bitgleich": False, "groesse_gleich": False, "groesse_neu": list(neu.size), "groesse_ref": list(ref.size)}
    d = np.abs(a - b)
    mse = float(((a - b).astype(np.float64) ** 2).mean())
    return {"bitgleich": bool((d == 0).all()), "groesse_gleich": True,
            "abweichend_anteil": round(float((d.max(-1) > 0).mean()), 6),
            "ueber_schwelle_anteil": round(float((d.max(-1) > SCHWELLE).mean()), 6),
            "max": int(d.max()), "mittel": round(float(d.mean()), 5),
            "psnr": 100.0 if mse < 1e-10 else round(float(10 * np.log10(255.0 ** 2 / mse)), 2),
            "alpha_max": int(d[..., 3].max())}


def innerhalb_toleranz(m: dict) -> bool:
    """Bit-identical, or PSNR and share of pixels above SCHWELLE within the fixed limits."""
    if m.get("bitgleich"):
        return True
    return bool(m.get("groesse_gleich") and m["psnr"] >= PSNR_MIN and m["ueber_schwelle_anteil"] <= ANTEIL_MAX)


def prompt_pruefen(e: dict, prompt: str) -> str:
    """'' if the built prompt matches the entry's check value, otherwise the reason."""
    soll = e.get("prompt_sha256")
    if soll and text_sha256(prompt) != soll:
        return texte.m("grund.wortlaut")
    return ""


def nachrechnen(e: dict, original: Image.Image, original_pfad: Path, backend, db: Path, werkbank: Path,
                referenz: Image.Image | None = None, fortschritt=None) -> dict:
    """Recompute an entry, preceded by its pre-passes in order (kern_rfr/vorlauf.py). If a pre-pass fails its check,
    the entry is not computed and the report names the pre-pass. Report as in `_rechnen`."""
    t0, fertig = time.time(), {}
    for v in e.get("vorlaeufe", []):
        b = _rechnen({"gebaeude": e["gebaeude"], **v}, original_pfad, backend, db, werkbank, fertig, None, fortschritt)
        if not b["innerhalb_toleranz"]:
            text = texte.m("grund.vorlauf", lauf=v["lauf"], grund=b["fehler"] or b.get("grund") or "")
            b = {"gebaeude": e["gebaeude"], "seed": e["seed"], "fehler": text if b["fehler"] else "", "prompt_ok": b["prompt_ok"],
                 "innerhalb_toleranz": False, "ergebnis": b["ergebnis"], "sekunden": round(time.time() - t0, 1)}
            return b if b["fehler"] else {**b, "grund": text}
        fertig[v["lauf"]] = Path(b["datei"])
    b = _rechnen(e, original_pfad, backend, db, werkbank, fertig, referenz, fortschritt)
    b["sekunden"] = round(time.time() - t0, 1)
    return b


def _ebene_ablegen(e: dict, original_pfad: Path, fertig: dict[str, Path], ordner: Path) -> str:
    """Build the input layer of a pass from the result of its pre-pass and store it in the job folder. Returns the path ('' without layer)."""
    if "ebene" not in e:
        return ""
    quelle = fertig.get(e["ebene"]["lauf"])
    if quelle is None:
        raise ValueError(texte.m("grund.vorlauf.fehlt", lauf=e["ebene"]["lauf"]))
    with Image.open(original_pfad) as o, Image.open(quelle) as q:
        eb = vorlauf.ebene_bauen(o, q, e["ebene"])
    ordner.mkdir(parents=True, exist_ok=True)
    eb.save(ordner / "ebene.png")
    return str(ordner / "ebene.png")


def _rechnen(e: dict, original_pfad: Path, backend, db: Path, werkbank: Path, fertig: dict[str, Path],
             referenz: Image.Image | None = None, fortschritt=None) -> dict:
    """Compute one pass (entry or pre-pass); `fertig`: result images of the pre-passes by name.
    `original_pfad` is the input image (the job reads it from disk). Report:
    {gebaeude, seed, prompt_ok, ergebnis_pixel_sha256, pixel_gleich_rezept, innerhalb_toleranz, ergebnis (pixelgleich |
    toleranz | abgelehnt | fehler), messwerte? and grund? of the acceptance, abweichung? (only with `referenz`), sekunden,
    fehler}; the result image is stored as `werkbank/jobs/<id>/nb_s<seed>.png`."""
    t0 = time.time()
    b = {"gebaeude": e["gebaeude"], "seed": e["seed"], "fehler": "", "prompt_ok": False, "innerhalb_toleranz": False, "ergebnis": "fehler",
         "sekunden": 0.0}
    try:
        prompt = promptdb.prompt_bauen(db, e["beschreibung"], e["vorlage"])
        grund = prompt_pruefen(e, prompt)
        b["prompt_ok"] = not grund
        if grund:
            b["fehler"] = grund
            b["sekunden"] = round(time.time() - t0, 1)
            return b
        aid = f"rezept-{e['gebaeude']}-" + (f"vorlauf-{e['lauf']}-" if "lauf" in e else "") + f"s{e['seed']}"
        ebene = _ebene_ablegen(e, original_pfad, fertig, ka.ordner(werkbank, aid))
        a = ka.Auftrag(id=aid, gebaeude=e["gebaeude"], beschreibung=e["beschreibung"],
                       prompt=prompt, vorlage=e["vorlage"], seeds=[e["seed"]], eingang=str(original_pfad), modell=e["modell"], ebene=ebene)
        er = ka.ausfuehren(a, backend, werkbank, fortschritt)[0]
        if er.fehler:
            b["fehler"] = er.fehler
            b["sekunden"] = round(time.time() - t0, 1)
            return b
        bild = Image.open(werkbank / "jobs" / a.id / er.nb).convert("RGBA")
        b["ergebnis_pixel_sha256"] = pixel_sha256(bild)
        b["pixel_gleich_rezept"] = b["ergebnis_pixel_sha256"] == e.get("ergebnis_pixel_sha256")
        b["datei"] = str(werkbank / "jobs" / a.id / er.nb)
        if referenz is not None:
            b["abweichung"] = abweichung(bild, referenz)
            b["innerhalb_toleranz"] = innerhalb_toleranz(b["abweichung"])
        elif b["pixel_gleich_rezept"]:
            b["innerhalb_toleranz"] = True
        else:
            with Image.open(original_pfad) as o:
                b["messwerte"] = abnahme.runden(abnahme.messen(bild, o))
            gruende = abnahme.beurteilen(b["messwerte"], e.get("kennzahlen"))
            b["innerhalb_toleranz"], b["grund"] = not gruende, "; ".join(gruende)
        b["ergebnis"] = "pixelgleich" if b["pixel_gleich_rezept"] else "toleranz" if b["innerhalb_toleranz"] else "abgelehnt"
    except Exception as ex:  # noqa: BLE001 – one entry after another
        b["fehler"] = f"{type(ex).__name__}: {ex}"[:500]
    b["sekunden"] = round(time.time() - t0, 1)
    return b
