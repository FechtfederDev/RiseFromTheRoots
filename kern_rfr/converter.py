"""Asset Converter: the workbench page without developer features, working on the user's own library.

Start: `python -m kern_rfr.converter [--bibliothek DIR] [--port 8766] [--lan]`. Descriptions come from the library's
prompt database, input images from `config.originale` (S2 detection), jobs run through the backend (ComfyUI at
`RFR_COMFY_URL` or a running instance on port 8188 or 8197; otherwise the converter starts and stops the setup's own
ComfyUI, see kern_rfr/backend/dienst.py). Results and history are stored in the library.
"Keep" copies the image to assets/eigene/ and records it in the recipe."""
import argparse
import ipaddress
import json
import re
import secrets
import signal
import socket
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from kern_rfr import anzeige, auftrag as kauftrag, bibliothek, ersetzen, fenster, gebaeudenamen, layout, promptdb, rezept, s2erkennung, texte
from kern_rfr.backend import dienst as kdienst

PORT = 8766
KENNUNG = "rfr-converter"
SEITE = Path(__file__).parent / "oberflaeche" / "werkbank.html"
STATISCH = SEITE.parent / "werkbank"
STATISCH_TYP = {".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8"}
COOKIE = "wb_t"
MODELL = "flux2klein"
VORLAGEN = ("flux2klein-key4", "flux2klein-key5")
MAX_SEEDS = kauftrag.MAX_SEEDS
WURZEL = Path(__file__).resolve().parents[1]   # release folder (game/, recipe/)


setup_befehl = kdienst.setup_befehl


class Converter:
    """State of a converter session: library, description database, backend, running jobs."""

    def __init__(self, wurzel: Path | None = None, backend=None, sprache: str = "de", dienst=None):
        """Use `backend` if given (tests), otherwise ComfyUI via `dienst` (default: the library's kdienst.Dienst,
        which starts ComfyUI on demand)."""
        self.sprache = texte.pruefen(sprache) or "de"
        self.w = Path(wurzel) if wurzel else bibliothek.wurzel()
        self.p = bibliothek.anlegen(self.w)
        self.backend = backend
        self.laeufe: dict[str, dict] = {}
        self._cache: dict = {}
        self.waechter: fenster.Waechter | None = None   # only with --browser: ends when the window is closed
        self._ctx: dict | None = None   # recipe and originals for replacing (expensive, loaded once per session)
        self.dienst = None if backend is not None else \
            dienst or kdienst.Dienst(self.w, t=lambda k, **werte: self.t(k, **werte), log=lambda x: print(x, flush=True))

    def t(self, schluessel: str, **werte) -> str:
        """Return a UI text in the selected language (`kern_rfr/texte/`)."""
        return texte.t(schluessel, self.sprache, **werte)

    def beschaeftigt(self) -> bool:
        """Return whether a job is running that closing the window must not abort."""
        return any(k.get("zustand") == "rechnet" for k in list(self.laeufe.values()))

    def puls(self) -> None:
        if self.waechter:
            self.waechter.puls()

    def hinweise(self) -> list[str]:
        """What is missing before graphics can be computed, with the way to fix it (shown on the page)."""
        out = []
        if not self.beschreibungen():
            out.append(self.t("c.hinweis.db"))
        if not bibliothek.config(self.w).get("originale"):
            out.append(self.t("c.hinweis.s2", befehl=setup_befehl()))
        return out

    # ---- Sources
    @property
    def db(self) -> Path:
        return promptdb.ordner(self.w)

    def beschreibungen(self) -> dict[str, str]:
        return promptdb.beschreibungen(self.db)

    def original(self, name: str) -> Path:
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", name):
            raise ValueError(self.t("c.name", name=repr(name)))
        d = bibliothek.config(self.w).get("originale")
        f = Path(d) / f"{name}.png" if d else None
        if f is None or not f.is_file():
            raise ValueError(self.t("c.original", name=name))
        return f

    # ---- Page functions
    def liste(self) -> dict:
        alle = sorted(self.beschreibungen())
        behalten = {d["gebaeude"] for d in rezept.verlauf_lesen(self.p["verlauf"])
                    if any(e.get("behalten") for e in d["ergebnisse"])}
        gruppen = promptdb.gruppen(self.db)
        namen = {n: gebaeudenamen.benennen(gruppen.get(n, ""), n, self.sprache) for n in alle}
        alle.sort(key=lambda n: (namen[n]["volk"], namen[n]["titel"]))
        return {"converter": True, "hinweise": self.hinweise(), "nachbessern": [], "haertefaelle": [], "objekte": [],
                "uebrige": [{"name": n, **namen[n]} for n in alle if n not in behalten],
                "freigegeben": [{"name": n, **namen[n]} for n in alle if n in behalten],
                "bilder": bool(bibliothek.config(self.w).get("originale")),
                "voelker": sorted({x["volk"] for x in namen.values() if x["volk"]})}

    def detail(self, name: str) -> dict:
        b = self.beschreibungen()
        if name not in b:
            raise KeyError(name)
        return {"converter": True, "name": name,
                **gebaeudenamen.benennen(promptdb.gruppen(self.db).get(name, ""), name, self.sprache), "haertefall": None, "zurueck": None,
                "beschreibung": b[name], "objekt": False, "vorlagen": list(VORLAGEN), "frei": self.aktuell(name),
                "jobs": self.ergebnisse(name), "paket": [], "uebermalung": None, "ersetzen": self.ersetzen_status()}

    def pruefen(self, text: str, vorlage: str) -> dict:
        return promptdb.pruefen(self.db, text, vorlage)

    def jobs(self, name: str | None = None) -> list[dict]:
        out = []
        for f in sorted((self.p["werkbank"] / "jobs").glob("*/job.json")):
            try:
                j = json.loads(f.read_text(encoding="utf-8"))
            except ValueError:
                continue
            if name is None or j["gebaeude"] == name:
                out.append(j)
        return out

    def job(self, jid: str) -> dict:
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", jid):
            raise ValueError(self.t("c.auftrag"))
        try:
            return json.loads((self.p["werkbank"] / "jobs" / jid / "job.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise ValueError(self.t("c.auftrag.unbekannt", jid=jid)) from None

    def nb(self, j: dict, seed: int) -> Path:
        return kauftrag.nb_datei(kauftrag.ordner(self.p["werkbank"], j["id"]), seed)

    def status(self, j: dict) -> dict:
        da = [s for s in j["seeds"] if self.nb(j, s).exists()]
        k = self.laeufe.get(j["id"], {})
        out = {"fertig": len(da), "von": len(j["seeds"]), "seeds_da": da}
        if len(da) == len(j["seeds"]):
            return out | {"zustand": "fertig", "text": self.t("c.fertig")}
        if k.get("zustand") == "fehler" or (not k and len(da) < len(j["seeds"])):
            return out | {"zustand": "fehler", "text": k.get("fehler") or self.t("c.unterbrochen")}
        if k.get("wartet") and self.dienst:   # ComfyUI is starting (indeterminate progress bar)
            return out | {"zustand": "startet", "text": self.t("c.comfy.startet", s=self.dienst.sekunden())}
        if not da and self.dienst and self.dienst.modell_laedt():
            return out | {"zustand": "rechnet", "text": self.t("c.comfy.laedt", n=0, von=len(j["seeds"])), "roh": 0,
                          "roh_von": len(j["seeds"])}
        return out | {"zustand": "rechnet", "text": self.t("c.rechnet", n=len(da), von=len(j["seeds"])), "roh": len(da),
                      "roh_von": len(j["seeds"])}

    def ergebnisse(self, name: str) -> list[dict]:
        kom = {}
        for z in self._kommentare():
            kom[(z["job"], z["seed"])] = z["text"]
        out = []
        for j in reversed(self.jobs(name)):
            s = self.status(j)
            out.append({**j, "status": s, "kommentar": kom.get((j["id"], None), ""), "agent": [],
                        "bilder": [{"seed": x, "kommentar": kom.get((j["id"], x), "")} for x in s["seeds_da"]]})
        return out

    def _kommentare(self) -> list[dict]:
        f = self.p["werkbank"] / "kommentare.jsonl"
        out = []
        for z in f.read_text(encoding="utf-8").splitlines() if f.is_file() else []:
            try:
                out.append(json.loads(z))
            except ValueError:
                pass
        return out

    def kommentar(self, jid: str, seed: int | None, text: str):
        self.job(jid)
        with (self.p["werkbank"] / "kommentare.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps({"job": jid, "seed": seed, "text": text, "zeit": time.strftime("%Y-%m-%dT%H:%M:%S")},
                               ensure_ascii=False) + "\n")

    def umgebung_pruefen(self) -> None:
        """If no ComfyUI responds and none can be started from the setup environment (never installed, or removed:
        library flag `umgebung_entfernt`), report how to restore it instead of failing with a connection error during
        a job."""
        if self.dienst is not None:
            self.dienst.pruefen()
        elif bibliothek.config(self.w).get("umgebung_entfernt") and not self.backend.lebt():
            raise ValueError(self.t("c.umgebung.entfernt", befehl=setup_befehl()))

    def rechnen(self, name: str, text: str, seeds: list[int], vorlage: str) -> dict:
        text = text.strip()
        if name not in self.beschreibungen():
            raise ValueError(self.t("c.nicht.db", name=name))
        fehler = self.pruefen(text, vorlage)["fehler"]
        if fehler:
            raise ValueError("; ".join(fehler))
        self.umgebung_pruefen()
        jid = time.strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(2)
        a = kauftrag.Auftrag(id=jid, gebaeude=name, beschreibung=text, prompt=promptdb.prompt_bauen(self.db, text, vorlage),
                             vorlage=vorlage, seeds=seeds, eingang=str(self.original(name)), modell=MODELL)
        a.pruefen()
        j = {"id": jid, "gebaeude": name, "modell": MODELL, "vorlage": vorlage, "beschreibung": text, "seeds": seeds,
             "auftrag": f"kern-{jid}", "zeit": a.zeit}
        o = self.p["werkbank"] / "jobs" / jid
        o.mkdir(parents=True)
        (o / "job.json").write_text(json.dumps(j, indent=1, ensure_ascii=False), encoding="utf-8")
        self.laeufe[jid] = {"zustand": "rechnet", "fertig": 0, "fehler": ""}

        def fortschritt(i, n, e):
            self.laeufe[jid].update(fertig=i)
            if self.dienst and e is not None and not getattr(e, "fehler", ""):
                self.dienst.bild_fertig()

        def rechnen_mit(be):
            res = kauftrag.ausfuehren(a, be, self.p["werkbank"], fortschritt)
            f = "; ".join(f"s{e.seed}: {e.fehler}" for e in res if e.fehler)
            self.laeufe[jid].update(zustand="fehler" if f else "fertig", fehler=f)
            rezept.verlauf_schreiben(self.p["verlauf"], a.als_dict(), [e.als_dict() for e in res], self.p["werkbank"])

        def lauf():
            try:
                if self.dienst is None:
                    rechnen_mit(self.backend)
                    return
                with self.dienst.auftrag():
                    self.laeufe[jid]["wartet"] = True
                    try:
                        be = self.dienst.holen()   # starts ComfyUI if none responds
                    finally:
                        self.laeufe[jid]["wartet"] = False
                    rechnen_mit(be)
            except ValueError as ex:   # message with recovery hint (environment missing, ComfyUI does not start)
                self.laeufe[jid].update(zustand="fehler", fehler=str(ex))
            except Exception as ex:  # noqa: BLE001
                self.laeufe[jid].update(zustand="fehler", fehler=f"{type(ex).__name__}: {ex}")
        threading.Thread(target=lauf, daemon=True).start()
        return j

    def behalten(self, jid: str, seed: int) -> dict:
        """Copy the image to assets/eigene/<gebäude>.png and mark it as kept in the history."""
        j = self.job(jid)
        src = self.nb(j, int(seed))
        if not src.is_file():
            raise ValueError(self.t("c.ergebnis.fehlt"))
        ziel = bibliothek.paket_ordner("eigene", self.w) / f"{j['gebaeude']}.png"
        ziel.parent.mkdir(parents=True, exist_ok=True)
        ziel.write_bytes(src.read_bytes())
        rezept.behalten_setzen(self.p["verlauf"], jid, int(seed))
        return {"datei": str(ziel.relative_to(self.w))}

    # ---- Replace in the installed package
    def einsatz(self) -> dict:
        """Library configuration; `spiel`, `paket` and `rezept` that were never set (`--spiel` etc.) come from the release
        folder: its recipe, and the game that contains the set (the installed one first, then `game/`)."""
        c = bibliothek.config(self.w)
        kopf = WURZEL / layout.REZEPT / "index.json"
        if c.get("spiel") and c.get("paket") and c.get("rezept") or not kopf.is_file():
            return c
        try:
            paket = c.get("paket") or json.loads(kopf.read_text(encoding="utf-8"))["kopf"]["id"]
        except (OSError, ValueError, KeyError, TypeError):
            return c
        orte = [Path(c["installation"]).expanduser()] if c.get("installation") else []
        orte.append(WURZEL / layout.SPIEL)
        spiel = next((o for o in orte if (o / "hd" / paket / "hd.json").is_file()), orte[0])
        assets = next((a for a in (spiel / "share" / "s25rttr" / "RTTR" / "assets", spiel / "RTTR" / "assets") if a.is_dir()), None)
        return {**c, "spiel": c.get("spiel") or str(spiel), "paket": paket, "rezept": c.get("rezept") or str(kopf.parent),
                "rttr": c.get("rttr") or (str(assets) if assets else "")}

    def ersetzen_ziel(self) -> Path | None:
        """Return `<spiel>/hd/<paket>` (see `einsatz`), None if unknown."""
        c = self.einsatz()
        if not c.get("spiel") or not c.get("paket"):
            return None
        return Path(c["spiel"]).expanduser() / "hd" / bibliothek.paket_ordner(c["paket"], self.w).name

    def ersetzen_status(self) -> dict:
        c = self.einsatz()
        if not c.get("spiel") or not c.get("paket") or not c.get("rezept"):
            return {"moeglich": False, "grund": self.t("c.ersetzen.fehlt")}
        z = self.ersetzen_ziel()
        if not (z / "hd.json").is_file():
            return {"moeglich": False, "grund": self.t("c.ersetzen.kein", ziel=z)}
        return {"moeglich": True, "grund": "", "paket": c["paket"]}

    def _kontext(self) -> dict:
        if self._ctx is None:
            c = self.einsatz()
            if not c.get("s2_pfad"):
                raise ValueError(self.t("c.s2.fehlt"))
            self._ctx = ersetzen.vorbereiten(Path(c["rezept"]).expanduser(), Path(c["s2_pfad"]).expanduser(),
                                             Path(c["rttr"]).expanduser() if c.get("rttr") else None)
        return self._ctx

    def aktuell(self, name: str) -> dict | None:
        z = self.ersetzen_ziel() if self.ersetzen_status()["moeglich"] else None
        if z and ersetzen.aktuell(z, name):
            return {"bild": True, "seed": "", "vorlage": "", "hand": False, "aktuell": True}
        return None

    def bild_aktuell(self, name: str) -> bytes:
        self.original(name)
        z = self.ersetzen_ziel()
        q = ersetzen.aktuell(z, name) if z else None
        if q is None:
            raise ValueError(self.t("c.paket.fehlt", name=name))
        return anzeige.png(anzeige.anzeige(self.original(name), q))

    def ersetzen(self, jid: str, seed: int) -> dict:
        """Swap the result of a run into the installed package (placement check, backup, log), then record it as kept
        in the history. Nothing changes if the check fails."""
        st = self.ersetzen_status()
        if not st["moeglich"]:
            raise ValueError(st["grund"])
        j = self.job(jid)
        r = ersetzen.ersetzen(self.nb(j, int(seed)), j["gebaeude"], self.ersetzen_ziel(), self._kontext(), self.w,
                              {"job": jid, "seed": int(seed), "vorlage": j["vorlage"]})
        self.behalten(jid, int(seed))
        self._cache.clear()
        return r

    def ersetzen_zurueck(self, name: str) -> dict:
        st = self.ersetzen_status()
        if not st["moeglich"]:
            raise ValueError(st["grund"])
        try:
            r = ersetzen.zurueck(self.ersetzen_ziel(), name, self.w)
        except ersetzen.ErsetzenFehler as e:
            raise ValueError(str(e)) from None
        self._cache.clear()
        return r

    def rezept_eintrag(self, name: str) -> dict:
        ziel = self.p["rezepte"] / f"{name}.rfr-rezept"
        e = rezept.eintrag_exportieren(self.p["verlauf"], name, ziel)
        return {"datei": str(ziel), "eintraege": 1, "text": ziel.read_text(encoding="utf-8"), "seed": e["seed"]}

    def rezept_export(self) -> dict:
        ziel = self.p["rezepte"] / f"rezept-{time.strftime('%Y%m%d-%H%M%S')}.rfr-rezept"
        es = rezept.exportieren(self.p["verlauf"], ziel)
        return {"datei": str(ziel), "eintraege": len(es), "text": ziel.read_text(encoding="utf-8")}

    def rezept_import(self, text: str) -> dict:
        es = rezept.lesen(text)   # validates format and fields, raises RezeptFehler
        self.p["rezepte"].mkdir(parents=True, exist_ok=True)
        ziel = self.p["rezepte"] / f"import-{time.strftime('%Y%m%d-%H%M%S')}.rfr-rezept"
        ziel.write_text(rezept.text_bauen(es, json.loads(text.splitlines()[0]).get("erzeugt")), encoding="utf-8")
        return {"datei": str(ziel), "eintraege": len(es), "gebaeude": [e["gebaeude"] for e in es]}

    def bild(self, name: str, quelle: Path | None) -> bytes:
        key = (name, str(quelle), quelle.stat().st_mtime_ns if quelle else 0)
        if key not in self._cache:
            self._cache[key] = anzeige.png(anzeige.anzeige(self.original(name), quelle))
        return self._cache[key]


def _handler(c: Converter, token: str | None):
    class H(BaseHTTPRequestHandler):
        server_version = f"{KENNUNG}/1"
        neues_cookie = False

        def log_message(self, fmt, *args):
            pass

        def _senden(self, status: int, body: bytes, typ: str):
            self.send_response(status)
            self.send_header("Content-Type", typ)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            if self.neues_cookie:
                self.send_header("Set-Cookie", f"{COOKIE}={token}; Path=/; Max-Age=31536000; SameSite=Strict; HttpOnly")
            self.end_headers()
            self.wfile.write(body)

        def _j(self, obj, status: int = 200):
            self._senden(status, json.dumps(obj, ensure_ascii=False).encode(), "application/json; charset=utf-8")

        def _erlaubt(self) -> bool:
            self.neues_cookie = False
            if token is None:
                return True
            q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            if any(secrets.compare_digest(t.encode(), token.encode()) for t in q.get("t", [])):
                self.neues_cookie = True
                return True
            for teil in (self.headers.get("Cookie") or "").split(";"):
                n, _, w = teil.strip().partition("=")
                if n == COOKIE and secrets.compare_digest(w.encode(), token.encode()):
                    return True
            self._j({"ok": False, "fehler": c.t("srv.zugang")}, 403)
            return False

        def do_GET(self):
            if not self._erlaubt():
                return
            t = [urllib.parse.unquote(x) for x in urllib.parse.urlsplit(self.path).path.strip("/").split("/")]
            try:
                if t == [""]:
                    self._senden(200, SEITE.read_bytes(), "text/html; charset=utf-8")
                elif len(t) == 2 and t[0] == "werkbank":
                    d = (STATISCH / t[1]).resolve()
                    if d.parent != STATISCH.resolve() or d.suffix not in STATISCH_TYP or not d.is_file():
                        raise FileNotFoundError(t[1])
                    self._senden(200, d.read_bytes(), STATISCH_TYP[d.suffix])
                elif t == ["api", "texte"]:
                    self._j(texte.seite(c.sprache))
                elif t == ["api", "puls"]:
                    c.puls()
                    self._j({"ok": True})
                elif t == ["api", "liste"]:
                    self._j(c.liste())
                elif t[:2] == ["api", "gebaeude"] and len(t) == 3:
                    self._j(c.detail(t[2]))
                elif t[:2] == ["bild", "original"] and len(t) == 3:
                    self._senden(200, c.bild(t[2], None), "image/png")
                elif t[:2] == ["bild", "roh"] and len(t) == 3:
                    self._senden(200, c.original(t[2]).read_bytes(), "image/png")
                elif t[:2] == ["bild", "frei"] and len(t) == 3:
                    self._senden(200, c.bild_aktuell(t[2]), "image/png")
                elif t[:2] == ["bild", "job"] and len(t) == 4:
                    j = c.job(t[2])
                    self._senden(200, c.bild(j["gebaeude"], c.nb(j, int(t[3]))), "image/png")
                else:
                    self._j({"ok": False, "fehler": c.t("srv.nichtgefunden")}, 404)
            except (ValueError, KeyError, OSError) as e:
                self._j({"ok": False, "fehler": str(e)}, 404)

        def do_POST(self):
            if not self._erlaubt():
                return
            try:
                a = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                p = urllib.parse.urlsplit(self.path).path
                if p == "/api/sprache":
                    if not texte.pruefen(a.get("sprache")):
                        raise ValueError(c.t("srv.sprache.ungueltig"))
                    c.sprache = texte.pruefen(a["sprache"])
                    self._j({"ok": True, "sprache": c.sprache})
                elif p == "/api/pruefen":
                    self._j(c.pruefen(a["text"], a["vorlage"]))
                elif p == "/api/rechnen":
                    seeds = [int(s) for s in re.split(r"[,\s]+", str(a["seeds"]).strip()) if s] if a.get("seeds") else \
                        [secrets.randbelow(2**31) for _ in range(max(1, min(MAX_SEEDS, int(a.get("anzahl", 3)))))]
                    self._j({"ok": True, "job": c.rechnen(a["name"], a["text"], seeds, a["vorlage"])})
                elif p == "/api/uebernehmen":
                    self._j({"ok": True, **c.behalten(a["job"], int(a["seed"]))})
                elif p == "/api/ersetzen":
                    self._j({"ok": True, **c.ersetzen(a["job"], int(a["seed"]))})
                elif p == "/api/ersetzen_zurueck":
                    self._j({"ok": True, **c.ersetzen_zurueck(a["name"])})
                elif p == "/api/rezept_eintrag":
                    self._j({"ok": True, **c.rezept_eintrag(a["name"])})
                elif p == "/api/kommentar":
                    c.kommentar(a["job"], a.get("seed"), a["text"])
                    self._j({"ok": True})
                elif p == "/api/rezept_export":
                    self._j({"ok": True, **c.rezept_export()})
                elif p == "/api/rezept_import":
                    self._j({"ok": True, **c.rezept_import(a["text"])})
                else:
                    self._j({"ok": False, "fehler": c.t("srv.nichtgefunden")}, 404)
            except (ValueError, KeyError, OSError, rezept.RezeptFehler) as e:   # ErsetzenFehler is a ValueError
                self._j({"ok": False, "fehler": str(e)}, 400)
    return H


def privat(host: str) -> bool:
    try:
        a = ipaddress.ip_address(host)
        return a.is_private and not a.is_unspecified   # 0.0.0.0 listens on all interfaces
    except ValueError:
        return False


def lan_adresse() -> str | None:
    """Return the private address of this machine (UDP connect without sending data)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        a = s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()
    return a if privat(a) else None


def server(c: Converter, port: int = PORT, host: str = "127.0.0.1", token: str | None = None) -> ThreadingHTTPServer:
    """Outside 127.0.0.1 allow only private addresses with an access key (the images derive from the original data)."""
    if host != "127.0.0.1":
        if not privat(host):
            raise ValueError(c.t("srv.lan.privat", host=host))
        if not token:
            raise ValueError(c.t("srv.lan.schluessel"))
    srv = ThreadingHTTPServer((host, port), _handler(c, token))
    srv.daemon_threads = True
    return srv


def lan_token(c: Converter) -> str:
    f = c.p["werkbank"] / "lan-token"
    if f.is_file() and len(t := f.read_text(encoding="utf-8").strip()) >= 16:
        return t
    t = secrets.token_urlsafe(16)
    f.write_text(t + "\n", encoding="utf-8")
    try:
        f.chmod(0o600)
    except OSError:
        pass
    return t


def main(argv: list[str] | None = None) -> int:
    bibliothek.utf8_ausgabe()
    sp = texte.erkennen(texte.aus_argumenten(argv))
    ap = argparse.ArgumentParser(prog="python -m kern_rfr.converter", description=texte.t("cli.conv.beschreibung", sp))
    ap.add_argument("--sprache", choices=texte.SPRACHEN, help=texte.t("cli.sprache", sp))
    ap.add_argument("--bibliothek", metavar="DIR", help=texte.t("cli.bibliothek", sp))
    ap.add_argument("--port", type=int, default=PORT, help=texte.t("cli.conv.port", sp))
    ap.add_argument("--lan", action="store_true", help=texte.t("cli.lan", sp))
    ap.add_argument("--browser", action="store_true", help=texte.t("cli.conv.browser", sp))
    ap.add_argument("--s2", metavar="ORDNER", help=texte.t("cli.conv.s2", sp))
    ap.add_argument("--promptdb", metavar="ORDNER", help=texte.t("cli.conv.promptdb", sp))
    ap.add_argument("--rezept-export", metavar="DATEI", help=texte.t("cli.conv.rezept-export", sp))
    ap.add_argument("--rezept-import", metavar="DATEI", help=texte.t("cli.conv.rezept-import", sp))
    ap.add_argument("--spiel", metavar="ORDNER", help=texte.t("cli.conv.spiel", sp))
    ap.add_argument("--paket", metavar="ID", help=texte.t("cli.conv.paket", sp))
    ap.add_argument("--rezept", metavar="ORDNER", help=texte.t("cli.conv.rezept", sp))
    ap.add_argument("--rttr", metavar="ORDNER", help=texte.t("cli.conv.rttr", sp))
    ap.add_argument("--ersetzen", nargs=2, metavar=("AUFTRAG", "SEED"), help=texte.t("cli.conv.ersetzen", sp))
    ap.add_argument("--ersetzen-zurueck", metavar="GEBAEUDE", help=texte.t("cli.conv.ersetzen-zurueck", sp))
    ap.add_argument("--rezept-eintrag", metavar="GEBAEUDE", help=texte.t("cli.conv.rezept-eintrag", sp))
    ap.add_argument("--rezept-einreihen", nargs=2, metavar=("EINTRAG", "BASIS"), help=texte.t("cli.conv.rezept-einreihen", sp))
    ap.add_argument("--ohne-server", action="store_true", help=texte.t("cli.conv.ohne-server", sp))
    a = ap.parse_args(argv)
    w = Path(a.bibliothek).expanduser().resolve() if a.bibliothek else bibliothek.wurzel()
    p = bibliothek.anlegen(w)
    if a.promptdb:
        bibliothek.config_setzen({"promptdb": str(Path(a.promptdb).expanduser().resolve())}, w)
    cfg = {k: str(Path(v).expanduser().resolve()) if k != "paket" else v
           for k, v in (("spiel", a.spiel), ("paket", a.paket), ("rezept", a.rezept), ("rttr", a.rttr)) if v}
    if cfg:
        bibliothek.config_setzen(cfg, w)
    if a.s2:
        r = s2erkennung.einrichten(a.s2, w)
        print(texte.t("cli.conv.s2.ausgabe", sp, status=r["status"]) + (texte.t("cli.conv.s2.name", sp, name=r.get("name"), treffer=r["treffer"], von=r["von"]) if r.get("von") else ""))
        for f in r.get("extraktion", {}).get("fehler", []):
            print(texte.t("cli.hinweis", sp, text=f))
        if r["status"] == "keine":
            return 2
    if a.rezept_export:
        es = rezept.exportieren(p["verlauf"], Path(a.rezept_export))
        print(texte.t("cli.conv.n.export", sp, n=len(es), datei=a.rezept_export))
        return 0
    if a.rezept_import:
        es = rezept.importieren(Path(a.rezept_import), p["rezepte"])
        print(texte.t("cli.conv.n.import", sp, n=len(es), ziel=p["rezepte"]))
        return 0
    c = Converter(w, sprache=sp)
    if a.ersetzen or a.ersetzen_zurueck or a.rezept_eintrag:
        try:
            r = (c.ersetzen(a.ersetzen[0], int(a.ersetzen[1])) if a.ersetzen else
                 c.ersetzen_zurueck(a.ersetzen_zurueck) if a.ersetzen_zurueck else c.rezept_eintrag(a.rezept_eintrag))
        except (ValueError, KeyError, OSError, rezept.RezeptFehler) as e:
            print(f"✗ {e}", file=sys.stderr)
            return 1
        print(json.dumps({k: v for k, v in r.items() if k != "text"}, ensure_ascii=False, indent=1))
        return 0
    if a.rezept_einreihen:
        n, b = Path(a.rezept_einreihen[0]), Path(a.rezept_einreihen[1])
        try:
            text = rezept.einreihen(b.read_text(encoding="utf-8") if b.is_file() else "", n.read_text(encoding="utf-8"))
        except (OSError, rezept.RezeptFehler) as e:
            print(f"✗ {e}", file=sys.stderr)
            return 1
        b.write_text(text, encoding="utf-8")
        print(texte.t("cli.conv.n.einreihen", sp, datei=b, n=len(text.splitlines()) - 1))
        return 0
    if a.ohne_server:
        return 0
    if a.lan:
        host = lan_adresse()
        if not host:
            print(texte.t("srv.lan.keine", sp), file=sys.stderr)
            return 2
        token = lan_token(c)
    else:
        host, token = "127.0.0.1", None
    zugang = f"?t={token}" if token else ""
    if fenster.belegt(host, a.port):
        url = f"http://{host}:{a.port}/{zugang}"
        if fenster.laeuft_schon(host, a.port, KENNUNG):   # second start: show the running converter again
            print(texte.t("cli.conv.schon", sp, url=url), flush=True)
            if a.browser:
                fenster.oeffnen(url, w / "fenster")
            return 0
        if not a.browser:
            print(texte.t("cli.setup.belegt", sp, port=a.port), file=sys.stderr)
            return 2
        a.port = 0   # another service holds the port: let the system pick a free one
    srv = server(c, a.port, host, token)
    url = f"http://{host}:{srv.server_address[1]}/{zugang}"
    print(texte.t("cli.conv.url", sp, url=url), flush=True)
    for h in c.hinweise():
        print(h, flush=True)
    anl = Path(__file__).parent.parent / "CONTRIBUTING.md"
    if anl.is_file():
        print(texte.t("cli.conv.weitergeben", sp, datei=anl), flush=True)
    print(c.dienst.hinweis(), flush=True)
    if a.browser:   # double click: own window, the server ends with it
        print(texte.t("cli.conv.offen", sp), flush=True)
        c.waechter = fenster.Waechter(fenster.oeffnen(url, w / "fenster"), c.beschaeftigt)
        c.waechter.laufen(lambda grund: srv.shutdown())
    bedienen(srv, c)
    return 0


def _signal(*_):
    raise KeyboardInterrupt


def signale_setzen() -> None:
    """Treat SIGTERM and a closed terminal (SIGHUP) like Ctrl+C so `bedienen` cleans up (main thread only)."""
    for name in ("SIGTERM", "SIGHUP"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), _signal)


def bedienen(srv: ThreadingHTTPServer, c: Converter) -> None:
    """Serve the page until Ctrl+C, SIGTERM or a closed terminal (SIGHUP), then stop the ComfyUI started by this
    process (it runs in its own session and would otherwise keep its VRAM); never stop an external instance."""
    signale_setzen()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
        if c.dienst is not None:
            c.dienst.beenden()


if __name__ == "__main__":
    raise SystemExit(main())
