"""Per-package asset information for the in-game asset viewer.

`hd/<paket>/assetinfo.json` lists every graphic of the package (area welt, base variant) with image, player colour
layer and what the package knows about its origin: model, description (prompt), seed, method, source. The data comes
from the provenance field in hd.json and, if available, a recipe (the package's rezept.json or the setup's recipe
block). Format: version VERSION, German field names as in hd.json. Standard library only."""
import json
from pathlib import Path

VERSION = 1
INFO_DATEI = "assetinfo.json"
KATALOG_DATEI = "assetkatalog.json"

# Catalogue categories in list order, with English titles (translated via gettext in the game).
KATEGORIEN = {
    "gebaeude": "Buildings", "baustelle": "Construction sites", "ware": "Wares", "flagge": "Flags",
    "grenzstein": "Border stones", "figur": "Figures", "arbeit": "Work", "kampf": "Fights", "tier": "Animals",
    "baum": "Trees", "granit": "Granite", "feld": "Fields", "umwelt": "Environment", "objekt": "Objects",
    "effekt": "Effects", "schiff": "Ships", "ui-welt": "Map symbols", "addon": "Addons",
}
# Categories without their own image in the archive (texture crops, shadows only): not shown in the viewer
OHNE_BILD = frozenset({"terrain", "kante", "weg", "schatten"})


def archivdatei(archiv: str) -> str:
    """Archive path from the extract index → file relative to the S2 folder or RttR share directory."""
    p = archiv.replace("\\", "/")
    for marke in ("/S2/", "/share/s25rttr/"):
        if marke in p:
            return p.split(marke, 1)[1]
    return p


def platzhalter(datei: str) -> str:
    """File relative to the S2 folder or RttR share directory → path with RttR placeholder."""
    return f"<RTTR_DATA>/{datei}" if datei.startswith("RTTR/") else f"<RTTR_GAME>/{datei}"


def katalog_kompakt(katalog: dict, index: dict) -> dict:
    """Catalogue (katalog.json) and image index ({file: entry} from index.json) → assetkatalog.json: all groups with
    their own image, per group the images as [archive, index] (archives as RttR paths with placeholder) and the kind.
    Names and numbers only, no pixels."""
    archive: dict[str, int] = {}
    gruppen = []
    for g in katalog["gruppen"]:
        if g["kategorie"] in OHNE_BILD:
            continue
        bilder = []
        for fr in g["frames"]:
            eb = next((e for e in fr["ebenen"] if e["rolle"] == "bild"), None)
            bild = index.get(eb["datei"]) if eb else None
            if bild is None:
                continue
            bilder.append([archive.setdefault(platzhalter(archivdatei(bild["archiv"])), len(archive)), int(bild["index"])])
        if bilder:
            gruppe = {"id": g["id"], "kategorie": g["kategorie"], "volk": g.get("volk") or "", "bilder": bilder}
            if g.get("art"):
                gruppe["art"] = g["art"]  # animation, stufen, varianten, einzelbild: the viewer plays animations
            gruppen.append(gruppe)
    vorhanden = {g["kategorie"] for g in gruppen}
    reihe = [k for k in KATEGORIEN if k in vorhanden] + sorted(vorhanden - KATEGORIEN.keys())
    return {"version": VERSION, "kategorien": [{"id": k, "titel": KATEGORIEN.get(k, k)} for k in reihe],
            "archive": list(archive), "gruppen": gruppen}


def katalog_aus_extract(extract: Path) -> dict | None:
    """assetkatalog.json from an extract folder (katalog.json and index.json), None if either is missing."""
    kp, ip = extract / "katalog.json", extract / "index.json"
    if not (kp.is_file() and ip.is_file()):
        return None
    index = {b["datei"]: b for b in json.loads(ip.read_text(encoding="utf-8"))["bilder"]}
    return katalog_kompakt(json.loads(kp.read_text(encoding="utf-8")), index)


def _seed(parameter) -> int | None:
    """First seed in the parameters, shallowest level first (geometry, field, render …)."""
    ebene = [parameter]
    while ebene:
        naechste = []
        for d in ebene:
            if isinstance(d, dict):
                if isinstance(d.get("seed"), int):
                    return d["seed"]
                naechste += [v for v in d.values() if isinstance(v, (dict, list))]
            elif isinstance(d, list):
                naechste += [v for v in d if isinstance(v, (dict, list))]
        ebene = naechste
    return None


def aus_herkunft(h: dict, blender_verfahren=frozenset()) -> dict:
    """Information from the provenance field of an hd.json entry (always present, even without a recipe).
    blender_verfahren: methods of the custom layer that render in Blender."""
    out = {}
    verfahren = h.get("verfahren")
    if verfahren:
        out["verfahren"] = verfahren
        par = h.get("parameter") or {}
        seed = _seed(par)
        if seed is not None:
            out["seed"] = seed
        if verfahren in blender_verfahren:
            out["modell"] = f"Blender {par['blender']}" if par.get("blender") else "Blender"
        if h.get("sommer"):
            s = h["sommer"]
            out["quelle"] = f"{s['archiv']}/{s['index']}" if isinstance(s, dict) else str(s)
    elif h.get("runde"):
        out["verfahren"] = h["runde"]
    if h.get("runde") and h.get("kandidat"):
        out["quelle"] = f"{h['runde']}:{h['kandidat']}"
    for k in ("tuer_von", "rueckfall_von", "dublette_von"):
        if h.get(k):
            out["quelle"] = f"{k.split('_')[0]} {h[k]}"
    return out


def aus_rezept(rez: dict) -> dict[tuple[str, int], dict]:
    """(archiv, index) → information from a recipe: provenance recipe (eintraege, winter, rueckfall, uhd-exp), style
    recipe (rezepte, oshd) or the entries of stage `erzeugen` (list from erzeugen.rfr with `gebaeude` =
    `<archiv>_<index>`, as computed by the setup)."""
    out: dict[tuple[str, int], dict] = {}
    for e in rez.get("erzeugen", []):
        a, _, i = str(e.get("gebaeude", "")).rpartition("_")
        if a and i.isdigit():
            seed = e.get("seed")
            out[(a, int(i))] = {"modell": e.get("modell"), "beschreibung": e.get("beschreibung"),
                                "seed": int(seed) if str(seed).isdigit() else seed,
                                "verfahren": ", ".join(str(x) for x in (e.get("verfahren"), e.get("vorlage"),
                                                                        e.get("nachbearbeitung")) if x)}
    for e in rez.get("eintraege", []):
        stufen = [s for s in e.get("stufen", []) if s.get("beschreibung") or s.get("prompt")]
        m = {"modell": e.get("modell"), "seed": e.get("seed"), "verfahren": e.get("workflow")}
        if stufen:
            m["beschreibung"] = stufen[-1].get("beschreibung") or stufen[-1].get("prompt")
        out[(e["archiv"], int(e["index"]))] = m
    for w in rez.get("winter", []):
        s = w.get("sommer") or {}
        for z in w.get("ziele", []):
            out[(z["archiv"], int(z["index"]))] = {
                "verfahren": "winter", "seed": (w.get("parameter") or {}).get("seed"),
                "quelle": f"{s.get('archiv')}/{s.get('index')}" if s else None}
    for r in rez.get("rueckfall", []):
        z = r["ziel"]
        out[(z["archiv"], int(z["index"]))] = {"verfahren": "rueckfall", "quelle": r.get("von")}
    for r in rez.get("rezepte", []):
        c = r.get("config") or {}
        teile = [c.get("pipeline"), c.get("variante"), f"denoise {c['denoise']}" if "denoise" in c else None]
        m = {"modell": (c.get("modell") or {}).get("name"), "seed": c.get("seed"),
             "beschreibung": r.get("prompt_effektiv") or c.get("prompt"),
             "verfahren": ", ".join(t for t in teile if t)}
        h = r.get("herkunft") or {}
        if h.get("runde") and h.get("kandidat"):
            m["quelle"] = f"{h['runde']}:{h['kandidat']}"
        for z in r.get("ziele", []):
            out[(z["archiv"], int(z["index"]))] = m
    return {k: {f: v for f, v in m.items() if v not in (None, "")} for k, m in out.items()}


def paket_info(ordner: Path, rezept: dict | None = None, blender_verfahren=frozenset()) -> dict:
    """assetinfo.json of a package from its hd.json; recipe: `rezept` (dict), else rezept.json in the folder."""
    ordner = Path(ordner)
    hd = json.loads((ordner / "hd.json").read_text(encoding="utf-8"))
    rp = ordner / "rezept.json"
    if rezept is None and rp.is_file():
        rezept = json.loads(rp.read_text(encoding="utf-8"))
    angaben = aus_rezept(rezept) if rezept else {}
    eintraege = []
    gesehen = set()
    for e in hd.get("eintraege", []):
        if e.get("variante") or e.get("bereich", "welt") != "welt" or not e.get("datei_original"):
            continue
        schluessel = (platzhalter(e["datei_original"]), int(e["index"]))
        if schluessel in gesehen:
            continue
        gesehen.add(schluessel)
        x = {"datei": schluessel[0], "index": schluessel[1], "bild": e["ebenen"]["bild"],
             "faktor": int(e.get("faktor", 1))}
        if e["ebenen"].get("spieler"):
            x["spieler"] = e["ebenen"]["spieler"]
        x.update(aus_herkunft(e.get("herkunft") or {}, blender_verfahren))
        x.update(angaben.get((e["archiv"], int(e["index"])), {}))
        eintraege.append(x)
    return {"version": VERSION, "id": hd.get("id") or ordner.name, "eintraege": eintraege}


def schreiben(datei: Path, inhalt: dict):
    """Write JSON compactly and atomically (first `.neu`, then rename)."""
    datei = Path(datei)
    tmp = datei.with_name(datei.name + ".neu")
    tmp.write_text(json.dumps(inhalt, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    tmp.replace(datei)
