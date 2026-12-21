"""Build the summer package during setup (recipe block `sommer`).

Turns the approved raw images of stage `erzeugen` (`<roh>/<archiv>_<index>.png`, master with detail factor F_m) into a
texture package in hd.json format. All processing (player colour, area mean, shadow, wall light, door) is done by
kern_rfr/sommer.gebaeude, shared with the asset pipeline.

  rezept_laden(ordner)        Header and block `sommer` from a split recipe folder; objects and lists are resolved
                              recursively.
  originale_lesen(s2, …)      All versions per (archive, index): S2 installation, Babylonians and all RttR add-ons;
                              `waehlen` picks the one matching the recipe checksum (add-on catapult next to vanilla).
  rttr_eingaenge_ablegen(..)  Input images of stage `erzeugen` for RttR originals, using the same reader.
  plan_pruefen(block, orig)   Missing or mismatching originals (target, shadow, door).
  bauen(...)                  Rebuilds each building into `<ziel>/bilder/` and writes the report atomically to
                              `sommer.json` after each entry; a restart keeps finished entries (`schon_fertig`). Each
                              part is compared with `soll` (reference pixel checksums): equal only for a bit-identical
                              raw image, otherwise reported as a deviation (not an error).
  hd_json(...)                hd.json of the package from header, summer reports, duplicates and optional winter
                              reports.
"""

import hashlib
import json
import os
import time
from pathlib import Path

import numpy as np
from PIL import Image

from kern_rfr import lst, texte
from kern_rfr import spiel as spielkopie
from kern_rfr import sommer as kern
from kern_rfr import winterbau as wb

FORMAT = "rfr-sommer"
BILDER = "bilder"
TEILE = ("bild", "schatten", "licht", "tuer", "tuer_licht")
ZIEL_FELDER = ("archiv", "datei_original", "index", "groesse", "nx", "ny", "pixel_sha256")


# ---------------------------------------------------------------- Recipe

def _verweis(ordner: Path, v: dict):
    if "datei" in v:
        return wb._json(ordner / v["datei"])
    d = ordner / v["ordner"]
    idx = wb._json(d / "index.json")
    if idx.get("art") == "liste":
        return [_verweis(d, t) for t in idx["teile"]]
    if idx.get("art") == "objekt":
        out = dict(idx.get("kopf") or {})
        out.update({k: _verweis(d, t) for k, t in (idx.get("teile") or {}).items()})
        return out
    raise ValueError(f"{d}: Teile-Art {idx.get('art')!r} unbekannt")


teil_laden = _verweis   # public for other recipe blocks (kern_rfr/bodenmaske.py)


def rezept_laden(ordner: Path) -> tuple[dict, dict | None]:
    """Return (recipe header, block `sommer` or None)."""
    ordner = Path(ordner)
    idx = wb._json(ordner / "index.json")
    t = (idx.get("teile") or {}).get("sommer")
    return idx.get("kopf") or {}, (_verweis(ordner, t) if t else None)


def _stellen(block: dict):
    """All original positions (file, archive, index, checksum) of the block: targets, shadows (from the target's
    file), doors, duplicates."""
    for g in block.get("gebaeude", []) + block.get("dubletten", []):
        d = g["ziel"].get("datei_original")
        for z in (g["ziel"], g.get("schatten"), (g.get("tuer") or {}).get("ziel")):
            if z:
                yield z.get("datei_original", d), z["archiv"], int(z["index"]), z.get("pixel_sha256")


def benoetigte_archive(block: dict) -> set[str]:
    return {a for _, a, _, _ in _stellen(block)}


# ---------------------------------------------------------------- Originals

def _datei(s2: Path, rttr: Path | None, rel: str) -> Path | None:
    """Resolve a recipe `datei_original` to a file: DATA/… in the S2 installation, RTTR/assets/… in the game (`rttr`)."""
    from kern_rfr.s2erkennung import _finde
    if rel.upper().startswith("RTTR/ASSETS/"):
        return _finde(Path(rttr), rel[len("RTTR/assets/"):]) if rttr is not None else None
    return _finde(Path(s2), rel)


def originale_lesen(s2: Path, block: dict, rttr: Path | None = None) -> dict[tuple[str, str, int], object]:
    """Map (datei_original, archive, index) to winterbau.Original for each position of the block, read directly from
    the LST archives: DATA/… from the S2 installation, RTTR/assets/… (Babylonians, add-ons, charburner) from `rttr` =
    share/s25rttr/RTTR/assets. This keeps the add-on catapult and the vanilla catapult at the same position apart."""
    pal = palette(s2)
    if pal is None:
        return {}
    out: dict[tuple[str, str, int], object] = {}
    dateien = {}
    for d, a, _, _ in _stellen(block):
        dateien.setdefault(d, set()).add(a)
    for d, archive in sorted(dateien.items()):
        p = _datei(s2, rttr, d) if d else None
        if p is None:
            continue
        try:
            bs = lst.archiv_lesen(p, pal)
        except (OSError, lst.LstFehler):
            continue
        for i, b in enumerate(bs):
            if b is not None:
                o = wb.Original(b.rgba(pal), (int(b.nx), int(b.ny)))
                for a in archive:
                    out[(d, a, i)] = o
    return out


def rttr_eingaenge_ablegen(block: dict, orig: dict, ziel: Path) -> dict:
    """Write input images of stage `erzeugen` for buildings whose original comes from the RttR assets (Babylonians,
    charburner, add-on indices, add-on catapults) as `<ziel>/<archiv>_<index>.png` (RGBA, like the S2 extractor), using
    the same reader as `originale_lesen`. Only images matching the recipe checksum are written; an S2 image with the
    same name (vanilla catapult) is overwritten, since the recipe defines which version is meant.
    Returns {abgelegt, fehlt}."""
    Path(ziel).mkdir(parents=True, exist_ok=True)
    out = {"abgelegt": 0, "fehlt": []}
    for g in block.get("gebaeude", []):
        z = g["ziel"]
        if not str(z.get("datei_original", "")).upper().startswith("RTTR/ASSETS/"):
            continue
        o = waehlen(orig, z)
        if o is None:
            out["fehlt"].append(g["id"])
            continue
        Image.fromarray(o.rgba, "RGBA").save(Path(ziel) / f"{z['archiv']}_{int(z['index'])}.png")
        out["abgelegt"] += 1
    return out


def waehlen(orig: dict, z: dict, datei: str | None = None):
    """Return the original for target `z` (file from z or `datei`), only if the recipe checksum matches."""
    o = orig.get((z.get("datei_original", datei), z["archiv"], int(z["index"])))
    return o if o is not None and (not z.get("pixel_sha256") or o.sha == z["pixel_sha256"]) else None


def plan_pruefen(block: dict, orig: dict) -> list[str]:
    f = []
    for d, a, i, sha in _stellen(block):
        o = orig.get((d, a, i))
        if o is None:
            f.append(texte.m("grund.s.fehlt", a=f"{a}/{i}", d=d))
        elif sha and o.sha != sha:
            f.append(texte.m("grund.s.abw", a=f"{a}/{i}", d=d))
    return f


def palette(s2: Path) -> np.ndarray | None:
    from kern_rfr.s2erkennung import _finde
    pp = _finde(Path(s2), wb.PALETTE)
    return lst.palette_lesen(pp) if pp else None


# ---------------------------------------------------------------- Rebuild

def roh_datei(roh: Path, g: dict) -> Path:
    """Return the raw image of stage `erzeugen` for a building (key `gebaeude` of recipe erzeugen.rfr)."""
    return Path(roh) / f"{g['ziel']['archiv']}_{g['ziel']['index']}.png"


def _namen(g: dict, f: int) -> dict:
    """File names: bilder/<archiv>_<index>_f<F>.png, _schatten.png, .licht.png; the door uses its own index."""
    s = f"{BILDER}/{g['ziel']['archiv']}_{g['ziel']['index']}_f{f}"
    n = {"bild": f"{s}.png", "schatten": f"{s}_schatten.png", "licht": f"{s}.licht.png"}
    if "tuer" in g:
        t = f"{BILDER}/{g['tuer']['ziel']['archiv']}_{g['tuer']['ziel']['index']}_f{f}"
        n.update(tuer=f"{t}.png", tuer_licht=f"{t}.licht.png")
    return n


def eintrag_sha256(g: dict, block: dict, roh_sha: str) -> str:
    """Recipe entry, player colour profile, light range and raw image checksum; a change in any of them triggers a
    rebuild."""
    vf = block.get("volksfarbe", {}).get(g.get("volksfarbe")) if g.get("volksfarbe") else None
    return hashlib.sha256(json.dumps({"g": g, "vf": vf, "bereich": block.get("licht_bereich", 1.5), "roh": roh_sha},
                                     sort_keys=True).encode()).hexdigest()


def _hd_eintrag(z: dict, f: int, bild: str, gruppe: str | None, **extra) -> dict:
    e = {k: z[k] for k in ("archiv", "datei_original", "index") if k in z}
    e.update(bereich="welt", faktor=f, nx=z["nx"], ny=z["ny"], groesse=list(z["groesse"]), ebenen={"bild": bild})
    if z.get("pixel_sha256"):
        e["pixel_sha256"] = z["pixel_sha256"]
    e["herkunft"] = {"runde": "setup", "verfahren": "sommer", **({"gruppe": gruppe} if gruppe else {}), **extra}
    return e


# Placement check per graphic: an image that fails it is not installed (status `rueckfall`) and the game shows the
# original at that position. Limit measured on a reference package of 159 buildings: coverage outside the original
# silhouette ×F plus a 2F margin at most 0.13 %, median 0; size and origin matched for all of them.
AUSSEN_GRENZE = 0.01


def einsatz_pruefen(bild: np.ndarray, orig: np.ndarray, f: int, z: dict, ursprung, rand: bool = True) -> list[str]:
    """Return the reasons against installing an HD image (empty = install): size equals original ×F, recipe origin
    equals the original's origin, transparent margin (coverage ≥ 128 outside the original silhouette ×F, dilated by
    2F px, at most AUSSEN_GRENZE of the coverage; `rand=False` skips it so snow may overhang), image not empty."""
    from PIL import ImageFilter
    gruende = []
    oh, ow = orig.shape[:2]
    if bild.ndim != 3 or bild.shape[2] != 4 or bild.shape[:2] != (oh * f, ow * f):
        return [texte.m("grund.s.groesse", ist=list(bild.shape[:2]), soll=[oh * f, ow * f], f=f)]
    if (z.get("nx"), z.get("ny")) != tuple(ursprung):
        gruende.append(texte.m("grund.s.ursprung", ist=f"{z.get('nx')},{z.get('ny')}", soll=f"{ursprung[0]},{ursprung[1]}"))
    deck = bild[..., 3] >= 128
    if not deck.any():
        return gruende + [texte.m("grund.s.leer")]
    gross = np.kron(orig[..., 3] > 0, np.ones((f, f), bool)).astype(np.uint8) * 255
    weit = np.asarray(Image.fromarray(gross).filter(ImageFilter.MaxFilter(2 * f + 1))) > 0
    aussen = float((deck & ~weit).sum() / deck.sum())
    if rand and aussen > AUSSEN_GRENZE:
        gruende.append(texte.m("grund.s.rand", x=aussen))
    return gruende


def nachrechnen(g: dict, block: dict, orig: dict, pal, roh: Path, ziel: Path) -> dict:
    """Rebuild one building of the block. Returns the report {id, status ok|ohne_roh|ohne_original|fehler|rueckfall,
    dateien {rel: pixel_sha256}, soll {part: equal}, eintraege (hd.json entries: building, door), eintrag_sha256,
    sekunden}."""
    t0 = time.monotonic()
    b = {"id": g["id"], "status": "ok", "fehler": "", "dateien": {}, "soll": {}, "eintraege": []}
    p = roh_datei(roh, g)
    if not p.is_file():
        return {**b, "status": "ohne_roh", "fehler": texte.m("grund.s.roh", name=p.name)}
    o = waehlen(orig, g["ziel"])
    so = waehlen(orig, g["schatten"], g["ziel"].get("datei_original")) if "schatten" in g else None
    to = waehlen(orig, g["tuer"]["ziel"]) if "tuer" in g else None
    if o is None or ("schatten" in g and so is None) or ("tuer" in g and to is None) or (g.get("licht") and pal is None):
        return {**b, "status": "ohne_original", "fehler": texte.m("grund.s.original", id=g["id"])}
    roh_sha = hashlib.sha256(p.read_bytes()).hexdigest()
    tuer = None
    if to is not None:
        tuer = {"orig": to.rgba, "x0": o.ursprung[0] - to.ursprung[0], "y0": o.ursprung[1] - to.ursprung[1],
                "verfahren": g["tuer"].get("verfahren")}
    vf = block.get("volksfarbe", {}).get(g["volksfarbe"]) if g.get("volksfarbe") else None
    try:
        with Image.open(p) as im:
            r = np.asarray(im.convert("RGBA"))
        x = kern.gebaeude(r, o.rgba, int(g["faktor"]), vf, so.rgba if so is not None else None,
                          pal if g.get("licht") else None, float(block.get("licht_bereich", 1.5)), tuer,
                          helligkeit=g.get("helligkeit"))
    except (ValueError, OSError) as e:
        return {**b, "status": "fehler", "fehler": str(e)[:300]}
    f = x["faktor"]
    gruende = einsatz_pruefen(x["bild"], o.rgba, f, g["ziel"], o.ursprung)
    if gruende:
        return {**b, "status": "rueckfall", "fehler": "; ".join(gruende)[:300], "sekunden": round(time.monotonic() - t0, 2)}
    n = _namen(g, f)
    (ziel / BILDER).mkdir(parents=True, exist_ok=True)
    for teil in TEILE:
        if x[teil] is None:
            continue
        sha = wb._speichern(x[teil], ziel / n[teil], "L" if teil.endswith("licht") else "RGBA")
        b["dateien"][n[teil]] = sha
        if teil in (g.get("soll") or {}):
            b["soll"][teil] = sha == g["soll"][teil]
    e = _hd_eintrag(g["ziel"], f, n["bild"], g.get("gruppe"), master_faktor=x["master_faktor"])
    if x["schatten"] is not None:
        e["schatten"] = {**{k: g["schatten"][k] for k in ("archiv", "index", "nx", "ny", "groesse", "pixel_sha256")
                            if k in g["schatten"]}, "bild": n["schatten"]}
    if x["licht"] is not None:
        e["licht"] = n["licht"]
    b["eintraege"].append(e)
    if x["tuer"] is not None:
        gr = (g.get("gruppe") or "")
        te = _hd_eintrag(g["tuer"]["ziel"], f, n["tuer"], gr[:-len("fertig")] + "tuer" if gr.endswith("/fertig") else None,
                         tuer_von=g["id"], tuer={"verfahren": tuer["verfahren"] or "weich", **(x["masse"] or {})})
        if x["tuer_licht"] is not None:
            te["licht"] = n["tuer_licht"]
        b["eintraege"].append(te)
    b["eintrag_sha256"] = eintrag_sha256(g, block, roh_sha)
    b["sekunden"] = round(time.monotonic() - t0, 2)
    return b


def schon_fertig(g: dict, block: dict, frueher: dict | None, roh: Path, ziel: Path) -> bool:
    """Return whether an entry can be reused: previous report ok, recipe entry and raw image unchanged, every file has
    the same pixels."""
    if not frueher or frueher.get("status") != "ok" or not frueher.get("dateien"):
        return False
    p = roh_datei(roh, g)
    if not p.is_file() or frueher.get("eintrag_sha256") != eintrag_sha256(g, block, hashlib.sha256(p.read_bytes()).hexdigest()):
        return False
    return all(wb._pixel_datei(ziel / n) == s for n, s in frueher["dateien"].items())


def laden(ziel: Path) -> dict[str, dict]:
    try:
        d = wb._json(Path(ziel) / "sommer.json")
        return {e["id"]: e for e in d.get("eintraege", []) if isinstance(e, dict) and isinstance(e.get("id"), str)}
    except (OSError, ValueError, AttributeError):
        return {}


def schreiben(ziel: Path, berichte: list[dict], kopf: dict) -> dict:
    """Write `sommer.json` atomically: header, counters (ok, gleich_soll = all parts bit-identical to the reference)
    and reports."""
    ziel.mkdir(parents=True, exist_ok=True)
    ok = [b for b in berichte if b.get("status") == "ok"]
    d = {"format": FORMAT, "version": 1, **kopf, "zeit": time.strftime("%FT%T"), "ok": len(ok), "gesamt": len(berichte),
         "gleich_soll": sum(1 for b in ok if b.get("soll") and all(b["soll"].values())), "eintraege": berichte}
    tmp = ziel / "sommer.json.tmp"
    tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, ziel / "sommer.json")
    return d


def bauen(block: dict, orig: dict, pal, roh: Path, ziel: Path, kopf: dict | None = None, nur: set[str] | None = None):
    """For each building (optionally only the ids in `nur`), reuse finished results or rebuild, writing `sommer.json`
    after each entry. Yields (index, entry, report, overall progress) per building."""
    ziel, roh = Path(ziel), Path(roh)
    frueher = laden(ziel)
    geb = [g for g in block.get("gebaeude", []) if nur is None or g["id"] in nur]
    berichte: list[dict] = []
    for i, g in enumerate(geb):
        if schon_fertig(g, block, frueher.get(g["id"]), roh, ziel):
            b = {**frueher[g["id"]], "uebersprungen": True}
        else:
            b = nachrechnen(g, block, orig, pal, roh, ziel)
            if b["status"] != "ok":
                for n in (frueher.get(g["id"]) or {}).get("dateien", {}):
                    (ziel / n).unlink(missing_ok=True)
        berichte.append(b)
        rest = [frueher[x["id"]] for x in geb[i + 1:] if x["id"] in frueher]
        yield i, g, b, schreiben(ziel, berichte + rest, kopf or {})


# ---------------------------------------------------------------- hd.json

def dubletten(block: dict, berichte: list[dict]) -> list[dict]:
    """Entries for duplicates (block `dubletten`): same files as the built source, target (archive, index, origin,
    size, checksum) of the duplicate."""
    quelle = {f"{e['archiv']}/{e['index']}": e for b in berichte if b.get("status") == "ok" for e in b["eintraege"]}
    out = []
    for d in block.get("dubletten", []):
        q = quelle.get(d["von"])
        if q is None:
            continue
        e = _hd_eintrag(d["ziel"], q["faktor"], q["ebenen"]["bild"], q["herkunft"].get("gruppe"), dublette_von=d["von"],
                        **({"tuer_von": d["tuer_von"]} if "tuer_von" in d else {}))
        if "schatten" in d and "schatten" in q:
            e["schatten"] = {**{k: d["schatten"][k] for k in ("archiv", "index", "nx", "ny", "groesse", "pixel_sha256")
                                if k in d["schatten"]}, "bild": q["schatten"]["bild"]}
        if d.get("licht") and q.get("licht"):
            e["licht"] = q["licht"]
        out.append(e)
    return out


def winter_eintraege(rezepte: list[dict], winter: dict, orig: dict, ordner: str) -> list[dict]:
    """hd.json entries of the winter buildings from `winter.json` (winterbau.bauen). The target comes from the winter
    original (`orig` as returned by winterbau.originale_lesen: (archive, index) -> original with origin, size and
    checksum), images under `ordner/`, shadow and door included."""
    ber = {b["id"]: b for b in winter.get("eintraege", []) if b.get("status") == "ok"}
    out = []

    def ziel(z: dict, rel: str, f: int, gruppe: str | None, **extra) -> dict | None:
        o = orig.get((z["archiv"], int(z["index"])))
        if o is None:
            return None
        return _hd_eintrag({**z, "nx": o.ursprung[0], "ny": o.ursprung[1], "groesse": list(o.groesse),
                            "pixel_sha256": o.sha}, f, f"{ordner}/{rel}", gruppe, **extra)

    for r in rezepte:
        b = ber.get(r["id"])
        if not b:
            continue
        z, f = r["ziele"][0], int(r["faktor"])
        stamm = f"{z['archiv']}_{z['index']}"
        e = ziel(z, f"{stamm}.png", f, r["id"], verfahren="winter")
        if e is None:
            continue
        e["herkunft"].update(runde="setup", verfahren="winter")
        if "schatten" in z and f"{stamm}_schatten.png" in b["dateien"]:
            so = orig.get((z["schatten"]["archiv"], int(z["schatten"]["index"])))
            if so is not None:
                e["schatten"] = {"archiv": z["schatten"]["archiv"], "index": z["schatten"]["index"], "nx": so.ursprung[0],
                                 "ny": so.ursprung[1], "groesse": list(so.groesse), "pixel_sha256": so.sha,
                                 "bild": f"{ordner}/{stamm}_schatten.png"}
        if f"{stamm}_spieler.png" in b["dateien"]:
            e["ebenen"]["spieler"] = f"{ordner}/{stamm}_spieler.png"
        out.append(e)
        if b.get("tuer") not in (None, "fehlt"):
            tz = r["tuer"]["ziel"]
            gid = r["id"][:-len("fertig")] + "tuer" if r["id"].endswith("/fertig") else None
            te = ziel(tz, f"{tz['archiv']}_{tz['index']}.png", f, gid, verfahren="winter",
                      tuer_von=f"{z['archiv']}/{z['index']}", tuer_sommer=r["tuer"]["sommer"])
            if te is not None:
                te["herkunft"]["verfahren"] = "winter"
                out.append(te)
    return out


def hd_json(ziel: Path, kopf: dict, berichte: list[dict], block: dict, winter_e: list[dict] | None = None) -> dict:
    """Write the package's hd.json atomically to `ziel/` (format read by the fork's HdAssets.cpp)."""
    eintraege = [e for b in berichte if b.get("status") == "ok" for e in b["eintraege"]]
    eintraege += dubletten(block, berichte) + list(winter_e or [])
    # buildings that are not installed are listed with a reason in hd.json (the game shows the original there)
    rueck = [{"stelle": b["id"], "status": b["status"], "grund": b.get("fehler", "")}
             for b in berichte if b.get("status") != "ok"]
    d = {"version": 1, "name": kopf.get("id"), "licht_bereich": block.get("licht_bereich", 1.5),
         **{k: kopf[k] for k in ("id", "titel", "experimentell", "freigegeben", "wandlicht_prozent") if k in kopf},
         "quelle": "Setup (kern_rfr/sommerbau.py, Rezeptblock sommer)", "erstellt": time.strftime("%FT%T"),
         "eintraege": eintraege, **({"rueckfall": rueck} if rueck else {})}
    _hd_schreiben(ziel, d)
    return d


_hd_schreiben = spielkopie.hd_schreiben
einsetzbar = spielkopie.einsetzbar   # shared with the SDXL path (kern_rfr/spiel.py, standard library only)


class SommerPaket(wb.SommerHdJson):
    """Summer source for winterbau.bauen from the built package: like SommerHdJson, but only summer entries (the winter
    entries of the same hd.json are not an input)."""

    def __init__(self, ordner: Path, hd: dict, rezepte: list[dict] | None = None):
        self.ordner = Path(ordner)
        self.hd = {**hd, "eintraege": [e for e in hd["eintraege"] if (e.get("herkunft") or {}).get("verfahren") != "winter"]}
        self.wahl = wb.sommer_wahl(rezepte or [])   # add-on and vanilla at the same position: summer original of the winter recipe
