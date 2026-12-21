"""Replace (asset converter): swap a kept result into the deployed game package.

Same computation as the setup (`sommerbau.nachrechnen`: nation colour, area average, shadow, wall light, door, then the
deployment check per graphic), but for a single building and into the already deployed package `<spiel>/hd/<paket>/`.

  vorbereiten(rezept, s2, rttr)       recipe block `sommer`, originals, palette (once per converter run, expensive)
  ersetzen(...)                       raw image → recompute into a side folder of the package → deployment check →
                                      back up old files → swap files one by one atomically → hd.json atomically. If the
                                      check fails, the package stays bit-identical (the previous graphic remains).
  zurueck(...)                        undo the last replacement (restore the backup)
The game reads hd.json at startup; a running game sees the change only after a restart. The caller chooses the target
(converter option `--spiel`)."""
import hashlib
import json
import os
import shutil
import time
from pathlib import Path

from kern_rfr import sommerbau


class ErsetzenFehler(ValueError):
    pass


SICHERUNG = "sicherung"
PROTOKOLL = "ersetzt.jsonl"
NEBEN = ".ersetzen"


def vorbereiten(rezept_ordner: Path, s2: Path, rttr: Path | None = None) -> dict:
    """Head, block `sommer`, originals, palette and deviations of the recipe. Raises ErsetzenFehler without block/palette."""
    kopf, block = sommerbau.rezept_laden(Path(rezept_ordner))
    if not block:
        raise ErsetzenFehler(f"Rezept {rezept_ordner} hat keinen Block `sommer`")
    pal = sommerbau.palette(Path(s2))
    if pal is None:
        raise ErsetzenFehler("Palette der S2-Installation nicht gefunden")
    orig = sommerbau.originale_lesen(Path(s2), block, rttr)
    return {"kopf": kopf, "block": block, "orig": orig, "pal": pal, "fehler": sommerbau.plan_pruefen(block, orig)}


def gebaeude_finden(block: dict, name: str) -> dict:
    """Block entry for a converter name `<archiv>_<index>` (e.g. rom_z_255 → rom_z/255)."""
    a, _, i = name.rpartition("_")
    for g in block.get("gebaeude", []):
        if g["id"] == f"{a}/{i}":
            return g
    raise ErsetzenFehler(f"{name} steht nicht im Rezept des Pakets (nur Gebäude des Blocks `sommer` lassen sich ersetzen)")


def _hd_lesen(paket: Path) -> dict:
    try:
        d = json.loads((paket / "hd.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ErsetzenFehler(f"{paket}/hd.json nicht lesbar ({e}): Setup noch nicht durchgelaufen oder Spielordner falsch") from None
    if not isinstance(d, dict) or not isinstance(d.get("eintraege"), list):
        raise ErsetzenFehler(f"{paket}/hd.json hat kein Feld `eintraege`")
    return d


def _atomar(ziel: Path, text: str) -> None:
    tmp = ziel.with_name(ziel.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, ziel)


def _gehoert(e: dict, g: dict) -> bool:
    """Entry of the building itself (not a duplicate) or of its door."""
    z = g["ziel"]
    return (e.get("tuer_von") == g["id"]) or (e.get("archiv") == z["archiv"] and e.get("index") == z["index"]
                                              and "tuer_von" not in e)


def _protokoll(w: Path, zeile: dict) -> None:
    p = w / "verlauf"
    p.mkdir(parents=True, exist_ok=True)
    with (p / PROTOKOLL).open("a", encoding="utf-8") as f:
        f.write(json.dumps(zeile, sort_keys=True, ensure_ascii=False) + "\n")


def ersetzen(bild: Path, name: str, paket: Path, ctx: dict, w: Path, herkunft: dict | None = None) -> dict:
    """Swap result image `bild` (master, like the raw image of stage erzeugen) for building `name` into the deployed
    package `paket` (`<spiel>/hd/<id>`). `ctx` from `vorbereiten`, `w` the library (backup, log).
    Returns {"status": "ersetzt", "dateien": [...], "sicherung": folder, "winter": hint} or raises ErsetzenFehler
    (package unchanged)."""
    paket, w = Path(paket), Path(w)
    g = gebaeude_finden(ctx["block"], name)
    d = _hd_lesen(paket)
    if not Path(bild).is_file():
        raise ErsetzenFehler("Ergebnisbild fehlt")
    neben = paket / NEBEN
    shutil.rmtree(neben, ignore_errors=True)
    try:
        roh = neben / "roh"
        roh.mkdir(parents=True)
        shutil.copyfile(bild, sommerbau.roh_datei(roh, g))
        stage = neben / "neu"
        b = sommerbau.nachrechnen(g, ctx["block"], ctx["orig"], ctx["pal"], roh, stage)
        if b["status"] != "ok":
            grund = {"rueckfall": "Einsatzprüfung nicht bestanden", "fehler": "Rechnung fehlgeschlagen",
                     "ohne_original": "Original fehlt oder weicht ab", "ohne_roh": "Rohbild fehlt"}.get(b["status"], b["status"])
            _protokoll(w, {"zeit": time.strftime("%FT%T"), "gebaeude": name, "paket": paket.name, "status": "abgelehnt",
                           "grund": b.get("fehler", ""), **(herkunft or {})})
            raise ErsetzenFehler(f"{grund}: {b.get('fehler', '')}. Das Paket bleibt unverändert, die bisherige Grafik gilt weiter")
        dateien = sorted(b["dateien"])
        # unique even for two runs per second; seconds and milliseconds come from the same clock reading, otherwise a run
        # at the second boundary ("…36" + "000" of …37.000) would sort before an earlier one in the same second
        jetzt = time.time_ns()
        zeit = time.strftime("%Y%m%d-%H%M%S", time.localtime(jetzt // 10**9)) + f"{jetzt % 10**9 // 10**6:03d}"
        sich = w / SICHERUNG / paket.name / f"{zeit}-{name}"
        sich.mkdir(parents=True)
        vorhanden = [r for r in dateien if (paket / r).is_file()]
        for r in vorhanden:
            (sich / r).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(paket / r, sich / r)
        shutil.copyfile(paket / "hd.json", sich / "hd.json")
        (sich / "info.json").write_text(json.dumps({"gebaeude": name, "neu": dateien, "vorhanden": vorhanden},
                                                   indent=1), encoding="utf-8")
        for r in dateien:
            (paket / r).parent.mkdir(parents=True, exist_ok=True)
            os.replace(stage / r, paket / r)
        d["eintraege"] = [e for e in d["eintraege"] if not _gehoert(e, g)] + b["eintraege"]
        stelle = f"{g['ziel']['archiv']}/{g['ziel']['index']}"
        d["rueckfall"] = [x for x in d.get("rueckfall", []) if x.get("stelle") != stelle]
        if not d["rueckfall"]:
            d.pop("rueckfall")
        _atomar(paket / "hd.json", json.dumps(d, indent=1, ensure_ascii=False) + "\n")
        fehlt = sommerbau.einsetzbar(paket, d)   # missing file → fall back to the original instead of aborting
    finally:
        shutil.rmtree(neben, ignore_errors=True)
    sha = hashlib.sha256(Path(bild).read_bytes()).hexdigest()
    res = {"status": "ersetzt", "gebaeude": name, "paket": paket.name, "dateien": dateien, "sicherung": str(sich),
           "rueckfall": fehlt,
           "winter": "Die Winterfassung dieses Gebäudes bleibt wie sie war (neu rechnen: Setup)." if any(
               e.get("herkunft", {}).get("verfahren") == "winter" for e in d["eintraege"]) else ""}
    _protokoll(w, {"zeit": time.strftime("%FT%T"), "gebaeude": name, "paket": paket.name, "status": "ersetzt",
                   "ergebnis_sha256": sha, "dateien": b["dateien"], "sicherung": str(sich), **(herkunft or {})})
    return res


def zurueck(paket: Path, name: str, w: Path) -> dict:
    """Undo the last replacement of `name` in the package: restore old files and hd.json from the backup, remove newly
    created files. The used backup is renamed to `….zurueck` and kept; another call restores the one before."""
    paket, w = Path(paket), Path(w)
    ordner = sorted((w / SICHERUNG / paket.name).glob(f"*-{name}")) if (w / SICHERUNG / paket.name).is_dir() else []
    if not ordner:
        raise ErsetzenFehler(f"Keine Sicherung für {name} in {paket.name}")
    s = ordner[-1]
    info = json.loads((s / "info.json").read_text(encoding="utf-8"))
    for r in info["neu"]:
        if r in info["vorhanden"]:
            tmp = paket / (r + ".tmp")
            shutil.copyfile(s / r, tmp)
            os.replace(tmp, paket / r)
        else:
            (paket / r).unlink(missing_ok=True)
    _atomar(paket / "hd.json", (s / "hd.json").read_text(encoding="utf-8"))
    _protokoll(w, {"zeit": time.strftime("%FT%T"), "gebaeude": name, "paket": paket.name, "status": "zurueck",
                   "sicherung": str(s)})
    s.rename(s.with_name(s.name + ".zurueck"))
    return {"status": "zurueck", "gebaeude": name, "dateien": info["neu"], "sicherung": str(s)}


def aktuell(paket: Path, name: str) -> Path | None:
    """Image of the building in the deployed package (for the "previous" comparison), None without package or entry."""
    try:
        d = _hd_lesen(Path(paket))
    except ErsetzenFehler:
        return None
    a, _, i = name.rpartition("_")
    for e in d["eintraege"]:
        if e.get("archiv") == a and str(e.get("index")) == i and "tuer_von" not in e:
            r = (e.get("ebenen") or {}).get("bild")
            if r and (Path(paket) / r).is_file():
                return Path(paket) / r
    return None
