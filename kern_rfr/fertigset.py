"""Export and import a finished texture set.

A set installed in a game (`<spiel>/hd/<paket>/`, terrain in `<spiel>/hd/<boden>/`, `assetkatalog.json`) is written
as a platform-neutral folder or zip with the manifest `rfr-set.json`, and can be installed on another machine with the
same S2 edition. No GPU, no models.

Manifest: {format "rfr-fertigset", version 1, set_id, erstellt, rezept {id, sha256}, s2 {edition, name, dateien {rel:
{sha256, groesse}}}, pakete [{id, art "texturen"|"boden", pfad "hd/<id>"}], dateien {"hd/<id>/<rel>": {sha256, groesse}}}.
Paths are relative and use `/` (`\\` is converted on read), without `..`, symlinks or case conflicts.

Import checks the manifest and every file checksum, and requires the target S2 copy to be recognised with the same
hashes as on export (otherwise it aborts without writing anything). Each graphic passes the placement check
(`sommerbau.einsatz_pruefen`) including the original checksum (`pixel_sha256`); a failing entry alone falls back to the
original (`rueckfall` in hd.json). A terrain or meta package with a bad file is rejected as a whole. Installation is
atomic (write `.neu`, then rename)."""
import hashlib
import json
import os
import re
import shutil
import time
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image

from kern_rfr import bibliothek, s2erkennung, sommerbau, texte

FORMAT = "rfr-fertigset"
VERSION = 1
MANIFEST = "rfr-set.json"
KATALOG = "assetkatalog.json"
NAME_OK = re.compile(r"^[A-Za-z0-9._\- ]+$")
# Import rejects sets with a former package id; installing the new id removes the old folder (otherwise a saved old id
# would keep the game on the old package)
ALTE_PAKET_IDS = bibliothek.ALTE_PAKET_IDS


class FertigsetFehler(Exception):
    """Abort with a message for the user; nothing in the game has been changed."""


def pfad_sauber(rel: str) -> str:
    """Normalise a manifest path to a relative path with `/`; raise on absolute paths, `..`, drives, empty or invalid
    names."""
    p = str(rel).replace("\\", "/")
    teile = p.split("/")
    if (not p or p.startswith("/") or re.match(r"^[A-Za-z]:", p) or any(t in ("", ".", "..") for t in teile)
            or any(not NAME_OK.match(t) or t.endswith(" ") or t.endswith(".") for t in teile)):
        raise FertigsetFehler(texte.m("fs.pfad", pfad=repr(rel)))
    return p


def _sha(p: Path) -> str:
    return s2erkennung.sha256_datei(p)


def _s2_block(s2: Path) -> dict:
    r = s2erkennung.erkennen(s2)
    if r["status"] != "erkannt":
        raise FertigsetFehler(texte.m("fs.s2.weiter", status=r["status"]))
    return {"edition": r["edition"], "name": r["name"], "dateien": s2erkennung.hashliste()[r["edition"]]["dateien"]}


def _sammeln(spiel_hd: Path, pid: str) -> dict[str, Path]:
    wurzel = spiel_hd / pid
    if not (wurzel / "hd.json").is_file():
        raise FertigsetFehler(texte.m("fs.paket", id=pid, ordner=wurzel))
    out, gesehen = {}, {}
    for dp, dn, fn in os.walk(wurzel):
        for n in [*dn, *fn]:
            if (Path(dp) / n).is_symlink():
                raise FertigsetFehler(texte.m("fs.symlink", datei=Path(dp) / n))
        for n in fn:
            p = Path(dp) / n
            rel = pfad_sauber(f"hd/{pid}/{p.relative_to(wurzel).as_posix()}")
            if rel.lower() in gesehen:
                raise FertigsetFehler(texte.m("fs.gross", a=rel, b=gesehen[rel.lower()]))
            gesehen[rel.lower()] = rel
            out[rel] = p
    return out


def exportieren(spiel: Path, ziel: Path, pakete: list[str], s2: Path, rezept_sha: str = "", melden=print) -> dict:
    """Write the packages from `<spiel>/hd/` and `assetkatalog.json` to `ziel` (folder or `.zip`) with manifest
    `rfr-set.json`."""
    ziel = Path(ziel)
    if ziel.exists() and (ziel.is_dir() and any(ziel.iterdir()) or ziel.is_file()):
        raise FertigsetFehler(texte.m("fs.ziel", ziel=ziel))
    hd = Path(spiel) / "hd"
    dateien: dict[str, Path] = {}
    meta = []
    for pid in pakete:
        d = _sammeln(hd, pid)
        hdj = json.loads(d[f"hd/{pid}/hd.json"].read_text(encoding="utf-8"))
        meta.append({"id": pid, "art": "texturen" if hdj.get("eintraege") else "boden", "pfad": f"hd/{pid}"})
        dateien.update(d)
    if (hd / KATALOG).is_file():
        dateien[f"hd/{KATALOG}"] = hd / KATALOG
    info = {rel: {"sha256": _sha(p), "groesse": p.stat().st_size} for rel, p in sorted(dateien.items())}
    sid = hashlib.sha256(json.dumps(info, sort_keys=True).encode()).hexdigest()[:16]
    m = {"format": FORMAT, "version": VERSION, "set_id": sid, "erstellt": time.strftime("%FT%T"),
         "rezept": {"id": pakete[0], "sha256": rezept_sha}, "s2": _s2_block(Path(s2)), "pakete": meta, "dateien": info}
    text = json.dumps(m, indent=1, ensure_ascii=False) + "\n"
    if ziel.suffix.lower() == ".zip":
        tmp = ziel.with_name(ziel.name + ".neu")
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED) as z:
            z.writestr(MANIFEST, text)
            for rel, p in sorted(dateien.items()):
                z.write(p, rel)
        os.replace(tmp, ziel)
    else:
        neu = ziel.with_name(ziel.name + ".neu")
        shutil.rmtree(neu, ignore_errors=True)
        for rel, p in dateien.items():
            (neu / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(p, neu / rel)
        (neu / MANIFEST).write_text(text, encoding="utf-8")
        if ziel.is_dir():
            ziel.rmdir()
        os.replace(neu, ziel)
    melden(texte.m("fs.export", id=sid, n=len(dateien), mb=sum(i["groesse"] for i in info.values()) / 2**20, ziel=ziel))
    return {"set_id": sid, "dateien": len(dateien), "pakete": [x["id"] for x in meta], "ziel": str(ziel)}


class Fortschritt:
    """Overall progress 0…1 across weighted stages.

    `stufe(name)` starts a stage, `teil(x)` reports its fraction 0…1. Progress is reported only forwards and at most
    every half percent so the UI does not jump."""

    def __init__(self, gewichte: dict[str, float], melden=None):
        summe = sum(gewichte.values()) or 1.0
        self.gewichte = {k: v / summe for k, v in gewichte.items()}
        self.melden = melden
        self.basis, self.name, self.anteil = 0.0, "", 0.0

    def stufe(self, name: str) -> None:
        """Start a new stage; always reports, so the UI shows the stage name even if the fraction is unchanged."""
        if self.name:
            self.basis += self.gewichte.get(self.name, 0.0)
        self.name = name
        self.anteil = max(self.anteil, min(1.0, self.basis))
        if self.melden:
            self.melden(self.anteil, name)

    def teil(self, x: float) -> None:
        a = min(1.0, self.basis + self.gewichte.get(self.name, 0.0) * max(0.0, min(1.0, x)))
        if self.melden and (a >= self.anteil + 0.005 or (a == 1.0 and self.anteil < 1.0)):
            self.anteil = a
            self.melden(a, self.name)

    def fertig(self) -> None:
        self.basis, self.name, self.anteil = 1.0, "fertig", 1.0
        if self.melden:   # always report: the final stage is shown even if the last stage already reported 100 %
            self.melden(1.0, "fertig")


def _entpacken(zp: Path, ziel: Path, fort: Fortschritt | None = None) -> Path:
    shutil.rmtree(ziel, ignore_errors=True)
    ziel.mkdir(parents=True)
    with zipfile.ZipFile(zp) as z:
        infos = [i for i in z.infolist() if not i.is_dir()]
        gesamt, fertig = sum(i.file_size for i in infos) or 1, 0
        for i in infos:
            if (i.external_attr >> 16) & 0o170000 == 0o120000:
                raise FertigsetFehler(texte.m("fs.symlink.zip", datei=i.filename))
            rel = pfad_sauber(i.filename)
            (ziel / rel).parent.mkdir(parents=True, exist_ok=True)
            with z.open(i) as q, (ziel / rel).open("wb") as o:
                shutil.copyfileobj(q, o)
            fertig += i.file_size
            if fort:
                fort.teil(fertig / gesamt)
    return ziel


def manifest_lesen(wurzel: Path) -> dict:
    p = Path(wurzel) / MANIFEST
    if not p.is_file():
        raise FertigsetFehler(texte.m("fs.kein", datei=MANIFEST, ordner=wurzel))
    try:
        m = json.loads(p.read_text(encoding="utf-8"))
    except ValueError as e:
        raise FertigsetFehler(texte.m("fs.json", datei=MANIFEST, fehler=e))
    if m.get("format") != FORMAT or m.get("version") != VERSION:
        raise FertigsetFehler(texte.m("fs.format", format=repr(m.get("format")), version=repr(m.get("version"))))
    m["dateien"] = {pfad_sauber(k): v for k, v in m["dateien"].items()}
    for x in m["pakete"]:
        x["pfad"] = pfad_sauber(x["pfad"])
        if x.get("id") in ALTE_PAKET_IDS:
            raise FertigsetFehler(texte.m("fs.alte_id", id=x["id"], neu=ALTE_PAKET_IDS[x["id"]]))
    return m


def alte_ablagen_entfernen(hd: Path, paket_id: str) -> list[str]:
    """Remove the folders `<hd>/<old id>` of the former ids of `paket_id` (ALTE_PAKET_IDS). Returns the removed ids."""
    weg = [alt for alt, neu in ALTE_PAKET_IDS.items() if neu == paket_id and (Path(hd) / alt).is_dir()]
    for alt in weg:
        shutil.rmtree(Path(hd) / alt)
    return weg


def s2_abgleichen(m: dict, s2: Path) -> dict:
    """Require the target S2 copy to be recognised and to have the same checksums as on export."""
    r = s2erkennung.erkennen(s2)
    if r["status"] != "erkannt":
        raise FertigsetFehler(texte.m("fs.s2.unbekannt", status=r["status"], name=m["s2"]["name"]))
    ist = s2erkennung.hashliste()[r["edition"]]["dateien"]
    if r["edition"] != m["s2"]["edition"] or ist != m["s2"]["dateien"]:
        raise FertigsetFehler(texte.m("fs.s2.andere", name=m["s2"]["name"], kopie=r["name"]))
    return r


def _tauschen(neu: Path, ziel: Path) -> None:
    alt = ziel.with_name(ziel.name + ".alt")
    shutil.rmtree(alt, ignore_errors=True)
    if ziel.exists():
        os.replace(ziel, alt)
    os.replace(neu, ziel)
    shutil.rmtree(alt, ignore_errors=True)


def _originale(s2: Path, rttr: Path | None, eintraege: list[dict]):
    """Map (datei_original, index) to winterbau.Original from the archives; missing files are skipped."""
    pal = sommerbau.palette(s2)
    arch: dict[str, list] = {}
    if pal is None:
        return lambda d, i: None
    for d in sorted({e.get("datei_original") for e in eintraege if e.get("datei_original")}):
        p = sommerbau._datei(s2, rttr, d)
        if p is None:
            continue
        try:
            arch[d] = sommerbau.lst.archiv_lesen(p, pal)
        except (OSError, sommerbau.lst.LstFehler):
            pass

    def holen(d, i):
        bs = arch.get(d)
        b = bs[i] if bs and 0 <= i < len(bs) else None
        return None if b is None else sommerbau.wb.Original(b.rgba(pal), (int(b.nx), int(b.ny)))
    return holen


def _paket_texturen(q: Path, pid: str, m: dict, schlecht: set, holen, stage: Path, schritt=None) -> dict:
    pre = f"hd/{pid}/"
    d = json.loads((q / pre / "hd.json").read_text(encoding="utf-8"))
    bleibt, rueck, ungeprueft = [], list(d.get("rueckfall", [])), 0
    for e in d["eintraege"]:
        if schritt:
            schritt()
        e["ebenen"] = {k: v.replace("\\", "/") for k, v in e["ebenen"].items()}
        stelle = f"{e.get('archiv')}/{e.get('index')}"
        dat = [*e["ebenen"].values(), (e.get("schatten") or {}).get("bild"), e.get("licht")]
        dat = [x.replace("\\", "/") for x in dat if x]
        try:
            falsch = [x for x in dat if pre + pfad_sauber(x) in schlecht or pre + x not in m["dateien"]]
        except FertigsetFehler as ex:
            falsch = [str(ex)]
        if falsch:
            rueck.append({"stelle": stelle, "status": "pruefsumme", "grund": texte.m("fs.datei", datei=falsch[0])})
            continue
        grund = ""
        if e.get("datei_original") and "bild" in e["ebenen"]:
            o = holen(e["datei_original"], int(e["index"]))
            if o is None:
                ungeprueft += 1
            elif e.get("pixel_sha256") and o.sha != e["pixel_sha256"]:
                grund = texte.m("fs.original")
            else:
                with Image.open(q / pre / e["ebenen"]["bild"]) as im:
                    g = sommerbau.einsatz_pruefen(np.asarray(im.convert("RGBA")), o.rgba, int(e.get("faktor", 1)), e, o.ursprung,
                                                  rand=(e.get("herkunft") or {}).get("verfahren") != "winter")   # snow may extend beyond the silhouette
                grund = "; ".join(g)
        else:
            ungeprueft += 1
        if grund:
            rueck.append({"stelle": stelle, "status": "rueckfall", "grund": grund})
        else:
            bleibt.append(e)
    d["eintraege"] = bleibt
    if rueck:
        d["rueckfall"] = rueck
    neu = stage / "hd" / pid
    sommerbau._hd_schreiben(neu, d)
    for e in bleibt:
        for x in [*e["ebenen"].values(), (e.get("schatten") or {}).get("bild"), e.get("licht")]:
            if x:
                (neu / x).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(q / pre / x, neu / x)
    for rel in m["dateien"]:   # files in the package root (assetinfo.json, LICENSE, ...)
        if rel.startswith(pre) and rel not in schlecht and not (neu / rel[len(pre):]).exists() and "/" not in rel[len(pre):]:
            (neu / rel[len(pre):]).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(q / rel, neu / rel[len(pre):])
    sommerbau.einsetzbar(neu, d)
    n = json.loads((neu / "hd.json").read_text(encoding="utf-8"))
    return {"eintraege": len(n["eintraege"]), "rueckfall": len(n.get("rueckfall", [])), "ungeprueft": ungeprueft,
            "rueckfall_beispiele": n.get("rueckfall", [])[:3], "status": "ok"}


# Share of each stage in the total duration, measured on a set of 535 MB, 1720 files, 791 graphics. Under Wine (42 s):
# unpack 11 %, checksums 19 %, originals 2 %, graphics 51 %, install 15 %; native on NVMe (7 s): 9/7/7/73/4 %.
# On a hard disk, unpacking, checksums and installation weigh more.
STUFEN = {"entpacken": 0.13, "pruefsummen": 0.20, "originale": 0.03, "grafiken": 0.47, "einsetzen": 0.17}


def _schlecht(q: Path, m: dict, fort: Fortschritt | None) -> set:
    """Return files that are missing or whose size or checksum differ; progress is reported by bytes."""
    gesamt, fertig, out = sum(i["groesse"] for i in m["dateien"].values()) or 1, 0, set()
    for rel, i in m["dateien"].items():
        if not (q / rel).is_file() or (q / rel).is_symlink() or (q / rel).stat().st_size != i["groesse"] or _sha(q / rel) != i["sha256"]:
            out.add(rel)
        fertig += i["groesse"]
        if fort:
            fort.teil(fertig / gesamt)
    return out


def uebernehmen(quelle: Path, spiel: Path, s2: Path, arbeit: Path, rttr: Path | None = None, melden=print, fortschritt=None) -> dict:
    """Check a set (folder or zip) and install it into `<spiel>/hd/`; log in `<arbeit>/fertigset/uebernahme.json`.
    `fortschritt(anteil, stufe)` receives the overall fraction 0…1 (stages `STUFEN`, without "entpacken" for a
    folder). On FertigsetFehler nothing has been changed."""
    quelle, spiel, arbeit = Path(quelle), Path(spiel), Path(arbeit)
    tmp = arbeit / "fertigset"
    fort = Fortschritt({k: v for k, v in STUFEN.items() if k != "entpacken" or quelle.is_file()}, fortschritt)
    if quelle.is_file():
        fort.stufe("entpacken")
        q = _entpacken(quelle, tmp / "entpackt", fort)
    else:
        q = quelle
    if not q.is_dir():
        raise FertigsetFehler(texte.m("fs.quelle", quelle=quelle))
    m = manifest_lesen(q)
    s2_abgleichen(m, s2)
    melden(texte.m("fs.passt", id=m.get("set_id"), rezept=m["rezept"]["id"], name=m["s2"]["name"]))
    fort.stufe("pruefsummen")
    schlecht = _schlecht(q, m, fort)
    melden(texte.m("fs.summen", ok=len(m["dateien"]) - len(schlecht), n=len(m["dateien"])))
    stage = tmp / "stage"
    shutil.rmtree(stage, ignore_errors=True)
    stage.mkdir(parents=True)
    bericht = {"set_id": m.get("set_id"), "pakete": {}, "schlechte_dateien": sorted(schlecht)[:50], "zeit": time.strftime("%FT%T")}
    tex = [x for x in m["pakete"] if x["art"] == "texturen"]
    alle = [json.loads((q / f"hd/{x['id']}/hd.json").read_text(encoding="utf-8")) for x in tex
            if f"hd/{x['id']}/hd.json" not in schlecht and (q / f"hd/{x['id']}/hd.json").is_file()]
    fort.stufe("originale")
    holen = _originale(Path(s2), rttr, [e for d in alle for e in d["eintraege"]])
    fort.stufe("grafiken")
    zahl, gezaehlt = sum(len(d["eintraege"]) for d in alle) or 1, [0]

    def schritt():
        gezaehlt[0] += 1
        fort.teil(gezaehlt[0] / zahl)
    for x in m["pakete"]:
        pid, pre = x["id"], f"hd/{x['id']}/"
        if f"{pre}hd.json" in schlecht or any(s.startswith(pre) for s in schlecht if x["art"] == "boden"):
            bericht["pakete"][pid] = {"status": "abgelehnt", "grund": texte.m("fs.beschaedigt")}
            melden(texte.m("fs.abgelehnt", id=pid))
        elif x["art"] == "texturen":
            bericht["pakete"][pid] = _paket_texturen(q, pid, m, schlecht, holen, stage, schritt)
        else:
            shutil.copytree(q / pre, stage / "hd" / pid)
            bericht["pakete"][pid] = {"status": "ok", "dateien": sum(1 for r in m["dateien"] if r.startswith(pre))}
    kat = f"hd/{KATALOG}"
    if kat in m["dateien"] and kat not in schlecht:
        shutil.copyfile(q / kat, stage / "hd" / KATALOG)
    # atomic: write each package to `.neu` first, then swap
    hd = spiel / "hd"
    hd.mkdir(parents=True, exist_ok=True)
    fort.stufe("einsetzen")
    ok = [pid for pid, b in bericht["pakete"].items() if b["status"] == "ok"]
    zahl_e, kopiert = sum(len(fn) for pid in ok for _, _, fn in os.walk(stage / "hd" / pid)) or 1, [0]

    def kopieren(q, z):   # one progress step per file
        shutil.copy2(q, z)
        kopiert[0] += 1
        fort.teil(kopiert[0] / zahl_e)
    for pid, b in bericht["pakete"].items():
        if b["status"] == "ok":
            neu = hd / (pid + ".neu")
            shutil.rmtree(neu, ignore_errors=True)
            shutil.copytree(stage / "hd" / pid, neu, copy_function=kopieren)
            _tauschen(neu, hd / pid)
            alte_ablagen_entfernen(hd, pid)
            melden(texte.m("fs.ein", id=pid, n=b.get("eintraege", b.get("dateien"))) + (texte.m("fs.ein.rueck", n=b["rueckfall"]) if b.get("rueckfall") else ""))
    if (stage / "hd" / KATALOG).is_file():
        shutil.copyfile(stage / "hd" / KATALOG, hd / (KATALOG + ".neu"))
        os.replace(hd / (KATALOG + ".neu"), hd / KATALOG)
    bericht["status"] = "ok" if all(b["status"] == "ok" for b in bericht["pakete"].values()) and not schlecht else "teilweise"
    (tmp / "uebernahme.json").write_text(json.dumps(bericht, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    shutil.rmtree(stage, ignore_errors=True)
    if quelle.is_file():
        shutil.rmtree(tmp / "entpackt", ignore_errors=True)
    fort.fertig()
    return bericht
