"""Model catalogue: files required per model with checksum, licence and source; verification, linking and resumable
download. Standard library only. Catalogue `modelle.json` (schema: `katalog_pruefen`).

A file is valid only with a matching sha256. If it already exists in a search folder (e.g. `~/ComfyUI/models`) it is
linked instead of copied or downloaded. Downloads write to `<ziel>.teil`, resume with `Range` and are renamed only after
the checksum passes; on a checksum mismatch the partial file is deleted."""
import hashlib
import json
import os
import shutil
import urllib.error
import urllib.request
from pathlib import Path

from kern_rfr import netz, texte

KATALOG = Path(__file__).with_name("modelle.json")
HEX64 = "0123456789abcdef"


class ModellFehler(RuntimeError):
    pass


def katalog(pfad: Path | None = None) -> dict:
    k = json.loads((pfad or KATALOG).read_text(encoding="utf-8"))
    katalog_pruefen(k)
    return k


def katalog_pruefen(k: dict) -> None:
    """Schema: per model name, licence, licence text and files with relative target (no `..`), sha256, size, https URL."""
    if k.get("format") != "rfr-modellkatalog" or k.get("version") != 1:
        raise ModellFehler("Katalog: Format oder Version unbekannt")
    if not k.get("modelle"):
        raise ModellFehler("Katalog: keine Modelle")
    for mid, m in k["modelle"].items():
        for f in ("name", "lizenz", "lizenz_text", "dateien"):
            if not m.get(f):
                raise ModellFehler(f"Katalog {mid}: Feld {f} fehlt")
        for d in m["dateien"]:
            rel = d.get("datei", "")
            if not rel or rel.startswith("/") or ".." in Path(rel).parts or "\\" in rel or ":" in rel:
                raise ModellFehler(f"Katalog {mid}: Zielpfad {rel!r} ungültig")
            s = d.get("sha256", "")
            if len(s) != 64 or any(c not in HEX64 for c in s):
                raise ModellFehler(f"Katalog {mid}/{rel}: sha256 ungültig")
            if not isinstance(d.get("groesse"), int) or d["groesse"] <= 0:
                raise ModellFehler(f"Katalog {mid}/{rel}: Größe fehlt")
            if not str(d.get("url", "")).startswith("https://"):
                raise ModellFehler(f"Katalog {mid}/{rel}: URL muss https sein")


def lizenzanzeige(m: dict) -> str:
    gb = sum(d["groesse"] for d in m["dateien"]) / 2**30
    zeilen = [texte.m("mod.anzeige", name=m["name"], lizenz=m["lizenz"], n=len(m["dateien"]), gb=gb),
              f"  {m.get('lizenz_text_' + texte.aktuell(), m['lizenz_text'])}"]
    zeilen += [f"  {d['datei']}  <-  {d['url']}" for d in m["dateien"]]
    return "\n".join(zeilen)


def sha256_datei(p: Path, fortschritt=None) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for block in iter(lambda: f.read(1 << 22), b""):
            h.update(block)
    return h.hexdigest()


def _gilt(p: Path, d: dict, merk: dict) -> bool:
    """File present with matching size and sha256 (a cache keyed by size and mtime avoids rehashing gigabytes)."""
    if not p.is_file() or p.stat().st_size != d["groesse"]:
        return False
    st = p.stat()
    schl = str(p.resolve())
    if merk.get(schl) == [d["sha256"], st.st_size, st.st_mtime_ns]:
        return True
    if sha256_datei(p) != d["sha256"]:
        return False
    merk[schl] = [d["sha256"], st.st_size, st.st_mtime_ns]
    return True


def _laden(url: str, ziel: Path, d: dict, fortschritt=None) -> None:
    teil = ziel.with_name(ziel.name + ".teil")
    ziel.parent.mkdir(parents=True, exist_ok=True)
    start = teil.stat().st_size if teil.is_file() else 0
    if start > d["groesse"]:
        teil.unlink()
        start = 0
    if start < d["groesse"]:
        req = urllib.request.Request(url, headers={"User-Agent": "rfr-setup", **({"Range": f"bytes={start}-"} if start else {})})
        try:
            with netz.oeffnen(req, timeout=60) as r:
                if start and r.status != 206:   # server ignores Range: restart from the beginning
                    start = 0
                with open(teil, "ab" if start else "wb") as f:
                    while block := r.read(1 << 20):
                        f.write(block)
                        start += len(block)
                        if fortschritt:
                            fortschritt(ziel.name, start, d["groesse"])
        except (urllib.error.URLError, OSError) as e:
            raise ModellFehler(texte.m("mod.abbruch", url=url, fehler=e)) from e
    if sha256_datei(teil) != d["sha256"]:
        teil.unlink()
        raise ModellFehler(texte.m("mod.summe", datei=ziel.name))
    os.replace(teil, ziel)


def pruefen(m: dict, wurzel: Path, suche: tuple = (), merkzettel: Path | None = None) -> dict:
    """Like `beschaffen` but without downloading, linking or deleting (`setup.py --nur-pruefen`). Per file:
    vorhanden | verlinkbar (matching file in `suche`) | fehlt (download required, size from the catalogue)."""
    merk = {}
    if merkzettel and merkzettel.is_file():
        try:
            merk = json.loads(merkzettel.read_text(encoding="utf-8"))
        except ValueError:
            merk = {}
    out = {}
    for d in m["dateien"]:
        if _gilt(Path(wurzel) / d["datei"], d, merk):
            out[d["datei"]] = "vorhanden"
        elif any(_gilt(Path(s) / d["datei"], d, merk) for s in suche):
            out[d["datei"]] = "verlinkbar"
        else:
            out[d["datei"]] = "fehlt"
    if merkzettel:
        merkzettel.parent.mkdir(parents=True, exist_ok=True)
        merkzettel.write_text(json.dumps(merk), encoding="utf-8")
    return out


def beschaffen(m: dict, wurzel: Path, suche: tuple = (), url_ersatz: str = "", fortschritt=None, merkzettel: Path | None = None) -> dict:
    """Provide all files of the model under `wurzel/<datei>`. `suche`: folders with the same layout (`<ordner>/<datei>`)
    whose matching files are linked. `url_ersatz`: base URL replacing the catalogue URL (tests, mirrors; file name
    appended). Returns per file: vorhanden | verlinkt | geladen."""
    merk = {}
    if merkzettel and merkzettel.is_file():
        try:
            merk = json.loads(merkzettel.read_text(encoding="utf-8"))
        except ValueError:
            merk = {}
    out = {}
    for d in m["dateien"]:
        ziel = Path(wurzel) / d["datei"]
        if _gilt(ziel, d, merk):
            out[d["datei"]] = "vorhanden"
            continue
        if ziel.is_symlink() or (ziel.exists() and not ziel.is_file()):
            ziel.unlink()   # broken or wrong link
        elif ziel.is_file():
            ziel.unlink()   # wrong size or checksum: do not reuse
        for s in suche:
            q = Path(s) / d["datei"]
            if q.resolve() != ziel.resolve() and _gilt(q, d, merk):
                ziel.parent.mkdir(parents=True, exist_ok=True)
                try:
                    os.symlink(q.resolve(), ziel)
                except OSError:   # Windows without privileges: hard link, else copy
                    try:
                        os.link(q, ziel)
                    except OSError:
                        shutil.copy2(q, ziel)
                out[d["datei"]] = "verlinkt"
                break
        else:
            url = (url_ersatz.rstrip("/") + "/" + Path(d["datei"]).name) if url_ersatz else d["url"]
            _laden(url, ziel, d, fortschritt)
            out[d["datei"]] = "geladen"
        _gilt(ziel, d, merk)
    if merkzettel:
        merkzettel.parent.mkdir(parents=True, exist_ok=True)
        merkzettel.write_text(json.dumps(merk), encoding="utf-8")
    return out
