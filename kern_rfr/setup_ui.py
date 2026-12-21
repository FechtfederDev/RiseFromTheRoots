"""Setup UI for "Rise from the Roots": an HTTP page on top of the core, with the same steps as `release/setup.py`.

Start: `python -m kern_rfr.setup_ui [--bibliothek DIR] [--port 8767] [--lan] [--s2 ORDNER] …` or `setup.py --oberflaeche`.
Two paths: with a finished set, choose the game copy and the set (file dialog via `dialog.py`), install it with a
progress bar and play. Starting the game and creating start menu and desktop shortcuts require an installed graphics
set (`spiel.grafikset`); without one only Return to the Roots would start, with an error message. Converting: detect
S2, check the system, confirm the licence, choose a model ("Advanced"), run (fetch models, ComfyUI,
`erzeugen.nachrechnen` per recipe entry, write the package) and finish ("Keep model?"). One run per process; the page
polls the state (`/api/stand`). ComfyUI and package functions come from `setup.py` (`setup/setup.py` in the release,
`release/setup.py` in the repository), so command line and UI follow the same path."""
import argparse
import importlib.util
import json
import os
import secrets
import subprocess
import sys
import threading
import time
import urllib.parse
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from kern_rfr import bibliothek, dialog, erzeugen, fenster, fertigset, installation, layout, modelle, rezept, s2erkennung, texte, verknuepfung
from kern_rfr import spiel as spielkopie
from kern_rfr.backend import comfyui
from kern_rfr.converter import COOKIE, lan_adresse, privat

PORT = 8767
OBERFLAECHE = Path(__file__).parent / "oberflaeche"
STATISCH = {"texte.js": ("werkbank/texte.js", "text/javascript; charset=utf-8"), "setup.css": ("setup/setup.css", "text/css; charset=utf-8"), "setup.js": ("setup/setup.js", "text/javascript; charset=utf-8"),
            "tokens.css": ("werkbank/tokens.css", "text/css; charset=utf-8")}
PHASEN = ("modelle", "comfyui", "erzeugen", "paket")
SET_STUFEN = tuple(fertigset.STUFEN)
INST_ANTEIL = 0.3   # share of the installation in the progress bar of the set import
VORSCHLAEGE = ("~/Spiele/S2", "~/Games/S2", "~/spiele/S2", "~/.steam/steam/steamapps/common/Settlers 2 Gold Edition",
               "~/GOG Games/Settlers 2 Gold", "~/Games/gog/the-settlers-2-gold-edition/drive_c/GOG Games/Settlers 2 Gold")
# Windows: the GOG installer and GOG Galaxy put the Gold Edition here; drives D: and E: are checked as well
VORSCHLAEGE_WIN = tuple(f"{lw}:/{o}" for lw in "CDE" for o in (
    "GOG Games/Settlers 2 Gold Edition", "GOG Games/Settlers 2 Gold", "Program Files (x86)/GOG Galaxy/Games/Settlers 2 Gold Edition",
    "Program Files (x86)/GOG.com/Settlers 2 Gold Edition", "Spiele/Siedler 2", "Spiele/S2"))


class Abbruch(Exception):
    pass


def set_erkennen(p: Path) -> bool:
    """Return whether `p` is a finished set (zip with `rfr-set.json` at the root, or a folder with it). Reads only the
    directory listing."""
    try:
        if p.is_dir():
            return (p / fertigset.MANIFEST).is_file()
        if p.suffix.lower() == ".zip" and p.is_file():
            with zipfile.ZipFile(p) as z:
                return fertigset.MANIFEST in z.namelist()
    except (OSError, zipfile.BadZipFile):
        pass
    return False


def setup_modul():
    """Load `setup.py` of the release folder (or the repository): ComfyUI setup and start, package writing, system
    check."""
    wurzel = Path(__file__).resolve().parent.parent
    for ordner in (wurzel / "setup", wurzel / "release"):
        if (ordner / "setup.py").is_file():
            sys.path.insert(0, str(ordner))
            try:
                spez = importlib.util.spec_from_file_location("rfr_setup", ordner / "setup.py")
                m = importlib.util.module_from_spec(spez)
                spez.loader.exec_module(m)
                return m
            finally:
                sys.path.remove(str(ordner))
    raise RuntimeError("setup.py nicht gefunden")


class Optionen:
    """Mirror of setup.py's command line options, as far as the UI needs them."""

    def __init__(self, **kw):
        self.s2 = ""
        self.nur = None
        self.paket = "rfr_flux"
        self.rezept = ""
        self.promptdb = ""
        self.backend = "auto"
        self.modelle_von = ""
        self.modell_quelle = ""
        self.comfy_ordner = ""
        self.comfy_python = ""
        self.comfy_url = ""
        self.rttr = ""
        self.spiel = ""
        self.ohne_boden = False
        self.vram_ignorieren = False   # at the user's own risk despite insufficient (or unreadable) VRAM
        self.ram_ignorieren = False   # insufficient RAM only warns (swap file, testing in a VM)
        self.ziel = ""                # install location; empty: last chosen location, otherwise the default
        self.verknuepfungen = None    # shortcuts as `startmenue,desktop` or `keine`; None: both checked
        for k, v in kw.items():
            if not hasattr(self, k):
                raise TypeError(k)
            setattr(self, k, v)


class Setup:
    def __init__(self, wurzel: Path | None = None, opt: Optionen | None = None, sprache: str = "de"):
        self.sprache = texte.pruefen(sprache) or "de"
        self.w = Path(wurzel) if wurzel else bibliothek.wurzel()
        self.p = bibliothek.anlegen(self.w)
        self.opt = opt or Optionen()
        self.m = setup_modul()
        self.lock = threading.Lock()
        self.s2: dict | None = None
        self.system: dict | None = None
        self.bestaetigt: set[str] = set()
        self.modell = ""
        self.lauf: dict = {"phase": "leer"}
        self.abschluss: dict = {"behalten": None, "entfernt": [], "umgebung": None}
        self.set: dict = {"zustand": "leer"}   # import of a finished set (fertigset.py), independent of a conversion run
        self.wahl = ""   # player's path: "set" (finished set, only game copy and install) or "umwandlung"
        self._vorschau_dateien: dict = {}   # original and new image of the most recently finished graphic
        self.lan = False   # UI served on the LAN: a file dialog would open on the wrong machine
        self._abbrechen = threading.Event()
        self._faden: threading.Thread | None = None
        self.waechter: fenster.Waechter | None = None   # only with --browser (double click): ends when the window is closed
        self.rez, self.db = self._quellen()
        # Windows without a supported card: no local conversion, the page only offers the set
        self.umwandlung_grund = self._windows_grund()
        # install location and shortcuts: the game from the release's game/ is installed to `ziel`
        self.spiel_fest = bool(self.opt.spiel)   # --spiel: fixed game folder, no installation
        vk = self.m.verknuepfungen_lesen(self.opt.verknuepfungen) if self.opt.verknuepfungen is not None else dict.fromkeys(verknuepfung.ARTEN, True)
        self.inst = {"ziel": self.opt.ziel or bibliothek.config(self.w).get("installation") or str(installation.vorgabe()),
                     **vk, "bericht": None, "verknuepfungen": {}}

    def t(self, schluessel: str, **werte) -> str:
        """Return a text in the selected language (`kern_rfr/texte/`)."""
        return texte.t(schluessel, self.sprache, **werte)

    def _windows_grund(self) -> str:
        return "" if (self.opt.comfy_url or self.opt.comfy_ordner) else (self.m.umwandlung_windows(self.sprache, self.opt.backend) or "")

    # ---- Sources
    def _quellen(self):
        o, m = self.opt, self.m
        rez = Path(o.rezept) if o.rezept else m.pfad_finden(m.R / layout.REZEPT / "erzeugen.rfr", m.R / "deploy" / "pakete" / o.paket / "erzeugen.rfr")
        db = Path(o.promptdb) if o.promptdb else m.pfad_finden(m.R / "promptdb" / "vorlagen.json", m.R / "deploy" / "promptdb" / "vorlagen.json")
        if db is not None and db.is_file():
            db = db.parent
        return rez, db

    def sichtbar(self) -> dict:
        """Catalogue models offered by the UI (catalogue field `ausgeblendet` hides a model)."""
        return {k: m for k, m in modelle.katalog()["modelle"].items() if not m.get("ausgeblendet")}

    # ---- Steps
    def vorschlaege(self, plattform: str | None = None) -> list[str]:
        out = []
        liste = VORSCHLAEGE_WIN if (plattform or os.name) == "nt" else VORSCHLAEGE
        for v in ([self.opt.s2] if self.opt.s2 else []) + [str(Path(x).expanduser()) for x in liste]:
            try:
                if v and s2erkennung.wurzel_finden(v) is not None and v not in out:
                    out.append(v)
            except OSError:
                pass
        return out

    def s2_einrichten(self, pfad: str) -> dict:
        if not pfad.strip():
            raise ValueError(self.t("u.pfad.leer"))
        r = s2erkennung.einrichten(Path(pfad).expanduser(), self.w)
        ex = r.get("extraktion", {"archive": {}, "fehler": []})
        self.s2 = {"status": r["status"], "pfad": r.get("pfad", pfad), "name": r.get("name", ""), "treffer": r.get("treffer"),
                   "von": r.get("von"), "grund": r.get("grund", ""), "sprites": sum(ex.get("archive", {}).values()),
                   "fehler": ex.get("fehler", [])[:5]}
        return self.s2

    def set_vorschlaege(self) -> list[str]:
        """Finished sets (zip or folder with `rfr-set.json`) in the release folder and one level above, e.g. on a USB
        stick next to the release; the page pre-fills the first one."""
        wurzel = self.m.R
        out = []
        for d in dict.fromkeys([wurzel, wurzel.parent]):
            try:
                kandidaten = sorted(d.iterdir())
            except OSError:
                continue
            for k in kandidaten:
                if str(k) not in out and set_erkennen(k):
                    out.append(str(k))
        return out

    def set_uebernehmen(self, quelle: str) -> None:
        """Check and install a finished set (folder or zip from another machine) in the background
        (`fertigset.uebernehmen`). Requires the detected S2 copy and the game; progress is in `stand()["set"]`."""
        if not quelle.strip():
            raise ValueError(self.t("u.set.leer"))
        if not self.s2 or self.s2["status"] != "erkannt":
            raise ValueError(self.t("u.set.s2"))
        spiel = self.spiel_ziel()
        if spiel is None:
            raise ValueError(self.t("u.set.spiel"))
        if self.quelle_spiel() is not None:
            installation.pruefen(self.quelle_spiel(), spiel)
        with self.lock:
            if self.set.get("zustand") == "laeuft":
                raise ValueError(self.t("u.set.laeuft"))
            self.set = {"zustand": "laeuft", "log": [], "quelle": quelle, "anteil": 0.0, "stufe": "spiel", "t0": time.time()}
            self.wahl = "set"

        def melden(z):
            self.set["log"] = (self.set["log"] + [z])[-200:]
        zehntel = [0]

        def fortschritt(anteil, stufe):   # overall fraction 0…1 for bar and percentage
            # log a line per new stage and every 10 %, as on the command line; otherwise the log would stay empty for
            # minutes while unpacking and checking
            if stufe != self.set.get("stufe") and stufe in SET_STUFEN:
                melden(self.t(f"se.stufe.{stufe}"))
            if int(anteil * 10) > zehntel[0]:
                zehntel[0] = int(anteil * 10)
                melden(self.t("u.set.prozent", p=zehntel[0] * 10, s=round(time.time() - self.set.get("t0", time.time()))))
            self.set.update(anteil=round(anteil, 4), stufe=stufe)

        def lauf():
            try:
                if self.quelle_spiel() is not None:
                    self.set.update(stufe="installieren")
                # installation takes a third of the bar (Wine: 30 s for 6471 files, then 26 s for the set)
                self.installieren(melden, lambda a: self.set.update(anteil=round(INST_ANTEIL * a, 4)))
                self.set.update(stufe="spiel")
                melden(self.t("se.stufe.spiel"))
                sb = self.m.spiel_bereit(Path(self.s2["pfad"]), spiel)
                if sb.get("status") != "ohne_spiel":
                    melden(self.t("u.log.spiel", n=sb.get("dateien"), mb=sb.get("mb")))
                b = fertigset.uebernehmen(Path(quelle).expanduser(), spiel, Path(self.s2["pfad"]), self.w,
                                          self.m._rttr_assets(self.opt.rttr or None), melden,
                                          lambda a, st: fortschritt(INST_ANTEIL + (1 - INST_ANTEIL) * a if self.inst["bericht"] else a, st))
                # playable only with an installed graphics set: then start and shortcuts, otherwise an error
                if not spielkopie.grafikset(spiel):
                    melden(self.t("u.set.ohne_grafik"))
                    self.set.update(zustand="fehler", fehler=self.t("u.set.ohne_grafik"), ohne_grafik=True, status=b["status"],
                                    pakete=b["pakete"], anteil=1.0, stufe="fertig")
                    return
                start = self.spielbereit(spiel, melden)
                self.set.update(zustand="fertig", status=b["status"], pakete=b["pakete"], schlecht=len(b["schlechte_dateien"]),
                                start=str(start) if start else "", anteil=1.0, stufe="fertig",
                                sekunden=round(time.time() - self.set.get("t0", time.time())))
            except (fertigset.FertigsetFehler, OSError, ValueError, KeyError, SystemExit) as e:   # spiel_bereit raises SystemExit
                melden(str(e))
                self.set.update(zustand="fehler", fehler=str(e))
        self._faden_set = threading.Thread(target=lauf, daemon=True)
        self._faden_set.start()

    # ---- Install location
    def quelle_spiel(self) -> Path | None:
        """The release's game/ to be installed; None with --spiel (fixed game folder) or in the repository."""
        return None if self.spiel_fest else self.m.release_spiel()

    def ziel_setzen(self, ziel: str | None = None, startmenue: bool | None = None, desktop: bool | None = None) -> dict:
        """Apply location and checkboxes from the page. The location is validated (absolute, not inside the setup
        folder, empty or an existing installation) and created only on installation. If already installed, changed
        checkboxes take effect immediately."""
        if ziel is not None and self.quelle_spiel() is not None:
            z = Path(ziel.strip()).expanduser()
            installation.pruefen(self.quelle_spiel(), z)
            self.inst["ziel"] = str(z)
        neu = {k: bool(v) for k, v in (("startmenue", startmenue), ("desktop", desktop)) if v is not None}
        self.inst.update(neu)
        spiel = self.spiel_ziel()
        if neu and self.inst["bericht"] is not None and spiel is not None and spielkopie.grafikset(spiel):
            self.inst["verknuepfungen"] = verknuepfung.setzen(spiel, self.inst)
        return self.installation_stand()

    def spiel_ziel(self) -> Path | None:
        """Game folder the setup installs into: the install location, or the folder given with --spiel."""
        return Path(self.inst["ziel"]) if self.quelle_spiel() is not None else self.m.spiel_ordner(self.opt.spiel)

    def installation_stand(self) -> dict:
        q, z = self.quelle_spiel(), self.spiel_ziel()
        return {"moeglich": q is not None, "ziel": str(z) if z else "", "vorgabe": str(installation.vorgabe()),
                "startmenue": self.inst["startmenue"], "desktop": self.inst["desktop"], "bericht": self.inst["bericht"],
                "verknuepfungen": self.inst["verknuepfungen"], **(installation.info(z) if z and q else {"vorhanden": False})}

    def installieren(self, melden, fortschritt=None) -> Path | None:
        """During a run (set import, conversion): install or update the game at the location. Shortcuts are created
        later by `spielbereit` once a graphics set is installed. Does nothing without a release game (--spiel,
        repository). Returns the game folder."""
        if self.quelle_spiel() is not None:
            b = self.m.installieren(Path(self.inst["ziel"]), self.w, melden, fortschritt)
            self.inst["bericht"] = b
            self.opt.spiel = b["ziel"]    # from here on like --spiel: original data, set and package go there
        return self.m.spiel_ordner(self.opt.spiel)

    def spielbereit(self, spiel: Path | None, melden) -> Path | None:
        """After installation: if the game contains a graphics set (`spiel.grafikset`), create shortcuts according to
        the checkboxes (release installation or --verknuepfungen) and return the start file. Without a graphics set
        return None: no start, no shortcut, since only Return to the Roots would start, with an error message."""
        start = self.m.spielkopie.start_datei(spiel) if spiel is not None else None
        if start is None or not spielkopie.grafikset(spiel):
            return None
        if self.inst["bericht"] is not None or self.opt.verknuepfungen is not None:
            self.inst["verknuepfungen"] = verknuepfung.setzen(spiel, self.inst)
            for z in verknuepfung.zeilen(self.inst["verknuepfungen"]):
                melden(z)
        return start

    def weg_waehlen(self, weg: str) -> str:
        """Record the player's path (buttons on the first page): "set" or "umwandlung"; conversion only where it is
        supported."""
        if weg not in ("set", "umwandlung"):
            raise ValueError(self.t("u.weg.unbekannt"))
        if weg == "umwandlung" and self.umwandlung_grund:
            raise ValueError(self.umwandlung_grund)
        self.wahl = weg
        return weg

    def durchsuchen(self, art: str, start: str = "") -> dict:
        """Native file dialog (kern_rfr/dialog.py) for the game folder ("s2") or the set ("set", zip or folder with
        rfr-set.json). Returns {"pfad": …} ("" on cancel) or {"rueckfall": True} if no dialog is available (use the
        text field)."""
        if art not in ("s2", "set", "ziel"):
            raise ValueError(self.t("u.weg.unbekannt"))
        if self.lan or not dialog.verfuegbar():
            return {"pfad": "", "rueckfall": True}
        titel = self.t({"s2": "u.dialog.s2", "set": "u.dialog.set", "ziel": "u.dialog.ziel"}[art])
        if art == "ziel":   # the location often does not exist yet: start in the nearest existing parent folder
            st = Path(start.strip()) if start.strip() else installation.vorgabe()
            while not st.is_dir() and st.parent != st:
                st = st.parent
            start = str(st)
        try:
            p = dialog.waehlen("zip" if art == "set" else "ordner", start.strip(), titel, self.t("u.dialog.filter"))
        except dialog.KeinDialog:
            return {"pfad": "", "rueckfall": True}
        if p and art == "ziel":
            p = str(installation.ordner_vorschlag(Path(p)))
        if p and art == "set" and Path(p).name.lower() == fertigset.MANIFEST:   # rfr-set.json selected: its folder is the set
            p = str(Path(p).parent)
        return {"pfad": p, "rueckfall": False}

    def weg(self) -> str:
        """Return "set" once a finished set has been imported and no conversion is running, otherwise "umwandlung"."""
        fertig = getattr(self, "set", {}).get("zustand") == "fertig"
        return "set" if fertig and getattr(self, "lauf", {}).get("phase", "leer") == "leer" else "umwandlung"

    def system_pruefen(self, vram_ignorieren: bool | None = None, weg: str | None = None) -> dict:
        """System check; `vram_ignorieren` ("install anyway" button) applies to the run from then on.
        `weg` "set" (import set, play) checks only what the game needs and never blocks (`spiel_bewerten`);
        "umwandlung" checks the limits of the generator. Defaults to `weg()`."""
        if vram_ignorieren is not None:
            self.opt.vram_ignorieren = bool(vram_ignorieren)
        weg = weg if weg in ("set", "umwandlung") else self.weg()
        basis = self.m.basis
        info = basis.system_erfassen(platz=self.w)
        if weg == "set":
            probleme, warnungen = self.m.spiel_bewerten(info, self.sprache)
            self.system = {"info": info, "backend": "", "weg": weg, "probleme": probleme, "warnungen": warnungen, "ok": not probleme,
                           "platz_gb": None, "vram_sperre": False, "vram_ignoriert": bool(self.opt.vram_ignorieren)}
            return self.system
        ms = self.sichtbar()   # VRAM limit of the default model (FLUX from 8 GB, below that a hint to a finished set)
        std = next((x for x in ms.values() if x.get("standard")), next(iter(ms.values()), {}))
        backend, probleme, warnungen = self.m.system_bewerten(info, self.opt.backend, std, self.sprache, self.opt.vram_ignorieren,
                                                                      self.opt.ram_ignorieren)
        vram = self.m.vram_pruefen(info, std, self.opt.backend, self.sprache)
        if self.opt.comfy_url or self.opt.comfy_ordner:
            warnungen = [*warnungen, *(self.t("u.warnung.comfy", text=x) for x in probleme)]
            probleme = []
        self.system = {"info": info, "backend": backend, "weg": weg, "probleme": probleme, "warnungen": warnungen,
                       "ok": not probleme, "platz_gb": basis.platz_gb(backend, basis.windows_rocm(info)),
                       # only the VRAM block remains: the UI then offers "install anyway"
                       "vram_sperre": bool(vram) and probleme == [vram], "vram_ignoriert": bool(self.opt.vram_ignorieren)}
        return self.system

    def modellwahl(self) -> dict:
        ms = self.sichtbar()
        standard = next((k for k, m in ms.items() if m.get("standard")), next(iter(ms)))
        return {"standard": standard, "modelle": [
            {"id": k, "name": m["name"], "standard": k == standard, "lizenz": m["lizenz"], "vram_gb": m.get("vram_gb"),
             "groesse_gb": round(sum(d["groesse"] for d in m["dateien"]) / 1e9, 1), "lizenz_text": modelle.lizenzanzeige(m),
             "lizenz_url": m.get("lizenz_url", ""), "bestaetigt": k in self.bestaetigt} for k, m in ms.items()]}

    def lizenz_bestaetigen(self, modell: str, ja: bool) -> None:
        if modell not in self.sichtbar():
            raise ValueError(self.t("u.modell.unbekannt"))
        (self.bestaetigt.add if ja else self.bestaetigt.discard)(modell)

    # ---- Run
    def starten(self, modell: str) -> None:
        with self.lock:
            if self._faden and self._faden.is_alive():
                raise ValueError(self.t("u.lauf.laeuft"))
            if modell not in self.sichtbar():
                raise ValueError(self.t("u.modell.unbekannt"))
            if modell not in self.bestaetigt:
                raise ValueError(self.t("u.lizenz.offen"))
            if not (self.s2 and self.s2["status"] != "keine"):
                raise ValueError(self.t("u.s2.offen"))
            if not self.rez or not self.db:
                raise ValueError(self.t("u.rezept.fehlt"))
            if grund := self._windows_grund():
                raise ValueError(grund)   # Windows without a supported card: the path is "import set"
            if self.system and self.system.get("weg") == "set":   # only the path without generator was checked
                s = self.system_pruefen(weg="umwandlung")
                if not s["ok"]:
                    raise ValueError("; ".join(s["probleme"]))
            self.modell = modell
            self._abbrechen.clear()
            self.abschluss = {"behalten": None, "entfernt": [], "umgebung": None}
            es = rezept.lesen(self.rez.read_text(encoding="utf-8"))
            if self.opt.nur:
                es = es[:self.opt.nur]
            self.lauf = {"phase": "modelle", "text": self.t("u.lauf.modelle"), "dateien": {}, "log": [], "ok": 0, "gesamt": len(es),
                         "rest_min": None, "t0": time.time(), "fehler": "",
                         "eintraege": [{"gebaeude": e["gebaeude"], "seed": e["seed"], "status": "wartet"} for e in es]}
            self._faden = threading.Thread(target=self._lauf, args=(modell, es), daemon=True)
            self._faden.start()

    def abbrechen(self) -> None:
        self._abbrechen.set()

    def _log(self, z: str) -> None:
        self.lauf["log"] = (self.lauf["log"] + [z])[-200:]

    def _pruefen_abbruch(self) -> None:
        if self._abbrechen.is_set():
            raise Abbruch()

    def _lauf(self, mid: str, es: list[dict]) -> None:
        L, m, o = self.lauf, self.m, self.opt
        comfy = None
        try:
            if self.quelle_spiel() is not None:
                self.installieren(self._log)
            k = modelle.katalog()
            mod = k["modelle"][mid]
            backend = (self.system or {}).get("backend") or m.basis.backend_waehlen(m.basis.system_erfassen(platz=self.w), o.backend,
                                                                               mod.get("vram_gb"))
            mdir = Path(o.comfy_ordner).expanduser() / "models" if o.comfy_ordner else self.w / "comfyui" / "models"

            def fort(n, i, g):
                self._pruefen_abbruch()
                L["dateien"][Path(n).name] = {"i": i, "g": g}

            suche = (Path(o.modelle_von).expanduser(),) if o.modelle_von else ()
            erg = modelle.beschaffen(mod, mdir, suche, o.modell_quelle or "", fort, self.w / "modelle-geprueft.json")
            L["modelle"] = {Path(n).name: s for n, s in erg.items()}
            self._log(self.t("u.log.modelle", liste=", ".join(f"{n} {s}" for n, s in L["modelle"].items())))
            self._pruefen_abbruch()
            # original data into the game (release/setup.py spiel_bereit); playable only with the graphics at the end
            sb = m.spiel_bereit(Path(bibliothek.config(self.w)["s2_pfad"]), m.spiel_ordner(o.spiel or None))
            if sb["status"] != "ohne_spiel":
                self._log(self.t("u.log.spiel", n=sb["dateien"], mb=sb["mb"]))
            L.update(phase="comfyui", text=self.t("u.lauf.comfy"))
            if o.comfy_url:
                be = comfyui.ComfyUI(o.comfy_url)
                if not be.lebt():
                    raise RuntimeError(self.t("u.comfy.tot", url=o.comfy_url))
            else:
                if o.comfy_ordner:
                    ordner, py = Path(o.comfy_ordner).expanduser(), o.comfy_python
                else:
                    ordner, py = m.comfy_einrichten(self.w, backend, k, m.basis.windows_rocm((self.system or {}).get("info") or m.basis.system_erfassen(platz=self.w)))
                    (ordner / "models").mkdir(exist_ok=True)
                comfy, be = m.dienst_starten(ordner, py, self.w / "comfyui.log", 300, backend,
                                             m.groesste_vram((self.system or {}).get("info"), backend), self.w)
            self._pruefen_abbruch()
            L.update(phase="erzeugen", text=self.t("u.lauf.erzeugen"))
            orig = Path(bibliothek.config(self.w)["originale"])
            # input images for RttR originals (Babylonians, add-ons), same reader as for summer
            s2p, pd = Path(bibliothek.config(self.w)["s2_pfad"]), self.w / "assets" / o.paket
            sv = m.sommer_vorbereiten(o.paket, s2p, o.rttr or None)
            _, rr = m.rttr_eingaenge(sv, orig, es)
            self._log(self.t("u.log.rttr", n=rr["abgelegt"]) + (self.t("u.log.rttr.ohne", n=rr["uebersprungen"]) if rr.get("uebersprungen") else ""))
            L["t0"] = t0 = time.time()
            pk, gerechnet = {"ok": 0}, 0
            if es:
                L["eintraege"][0]["status"] = "laeuft"
            # package after each entry; a restart skips passed entries (release/setup.py umwandeln)
            for i, e, b, pk in m.umwandeln(es, be, orig, self.db, self.w / "werkbank", self.w / "assets" / o.paket,
                                           erzeugen.datei_sha256(self.rez), o.nur, self.sprache):
                eintrag = L["eintraege"][i]
                ok = bool(b["innerhalb_toleranz"])
                gerechnet += not b.get("uebersprungen")
                eintrag.update(status="ok" if ok else "abweichung", sekunden=b["sekunden"], fehler=b["fehler"] or b.get("grund") or "",
                               pixel_gleich=bool(b.get("pixel_gleich_rezept")), prompt_ok=bool(b["prompt_ok"]),
                               uebersprungen=bool(b.get("uebersprungen")))
                L["ok"] += ok
                self._vorschau_setzen(i, e, b, ok, orig)
                L["rest_min"] = round((time.time() - t0) / max(gerechnet, 1) * (len(es) - i - 1) / 60) if gerechnet else 0
                zustand = m.ergebnis_text(b, self.sprache)
                self._log(self.t("u.log.eintrag", i=i + 1, n=len(es), gebaeude=e["gebaeude"], zustand=zustand, s=b["sekunden"]))
                self._pruefen_abbruch()
                if i + 1 < len(es):
                    L["eintraege"][i + 1]["status"] = "laeuft"
            def lade_fort(n, g):
                L["text"] = self.t("u.lauf.ladebild", n=n, gesamt=g)
                self._pruefen_abbruch()
            lb = m.ladebilder(o.paket, self.db, s2p, pd, be, o.nur, lade_fort)
            if lb["gesamt"]:
                self._log(self.t("u.log.ladebild", ok=lb["ok"], gesamt=lb["gesamt"]))
            # summer package from the raw images (recipe block sommer, kern_rfr/sommerbau.py), no model
            if sv["block"]:
                L.update(phase="sommer", text=self.t("u.lauf.sommer"))
                L["sommer"] = {"fertig": 0, "gesamt": len(sv["block"]["gebaeude"]), "ok": 0, "gleich_soll": 0,
                               "originale_fehlen": len(sv["fehler"])}
                d = {"eintraege": []}
                for i, g, b, d in m.sommerbau.bauen(sv["block"], sv["orig"], sv["pal"], pd, pd / "hd", {"rezept": o.paket}):
                    L["sommer"].update(fertig=i + 1, ok=d["ok"], gleich_soll=d["gleich_soll"])
                    self._pruefen_abbruch()
                m.sommerbau.hd_json(pd / "hd", sv["kopf"], d["eintraege"], sv["block"])
                self._log(self.t("u.log.sommer", ok=L["sommer"]["ok"], gesamt=L["sommer"]["gesamt"]))
            # winter from the summer images, no model (recipe block winter, release/setup.py winter_umwandeln)
            L.update(phase="winter", text=self.t("u.lauf.winter"))
            v = m.winter_vorbereiten(o.paket, s2p, o.rttr or None)
            L["winter"] = {"fertig": 0, "gesamt": len(v["rezepte"]), "ok": 0, "tueren": 0, "originale_fehlen": len(v["fehler"])}
            for i, r, b, d in m.winter_umwandeln(v, pd, sv):
                L["winter"].update(fertig=i + 1, ok=d["ok"], tueren=d["tueren"])
                self._pruefen_abbruch()
            self._log(self.t("u.log.winter", ok=L["winter"]["ok"], gesamt=L["winter"]["gesamt"], tueren=L["winter"]["tueren"]))
            L.update(phase="paket", text=self.t("u.lauf.paket"))
            if sv["block"]:
                L["einsetzen"] = m.einsetzen(sv, v, pd, m.spiel_ordner(o.spiel or None), o.paket, es)
                if m.spiel_ordner(o.spiel or None) and not o.ohne_boden:   # terrain as in step 10 of the command line, no model; on failure the original terrain stays
                    L.update(phase="boden", text=self.t("u.lauf.boden"))
                    L["boden"] = m.boden_lauf(self.w, m.spiel_ordner(o.spiel or None))
            # start and shortcuts only with imported graphics in the game; none imported: no start, message
            spiel = m.spiel_ordner(o.spiel or None)
            ohne = spiel is not None and not spielkopie.grafikset(spiel)
            if ohne:
                self._log(self.t("u.lauf.ohne_grafik"))
            start = self.spielbereit(spiel, self._log)
            # disk space the final step can free: measured once, not on every poll
            if not (o.comfy_ordner or o.comfy_url):
                L["umgebung_gb"] = round(sum(m.groesse(x) for x in m.umgebung_teile(self.w)) / 1e9, 1)
            L.update(phase="fertig", text=self.t("u.lauf.fertig"), ok=pk["ok"], paket=str(self.w / "assets" / o.paket), sekunden=round(time.time() - L["t0"]),
                     start=str(start) if start else "", ohne_grafik=ohne)
        except Abbruch:
            L.update(phase="abgebrochen", text=self.t("u.lauf.abbruch"))
        except BaseException as ex:  # noqa: BLE001 – the thread must not take the UI down
            L.update(phase="fehler", text=self.t("u.lauf.fehler"),
                     fehler=(str(ex) if isinstance(ex, m.ProbeFehler) else f"{type(ex).__name__}: {ex}")[:800])
        finally:
            if comfy is not None:
                comfyui.beenden(comfy)

    # ---- Preview: the most recently finished graphic (original small, then the converted one) as progress display.
    # The page only receives name, state and a key; the images are served by `/api/vorschau/<art>?v=<schlüssel>` (only
    # these two files, no path from the page). Derivatives of the original data never leave the machine; on the LAN
    # only with an access key.
    def _vorschau_setzen(self, i: int, e: dict, b: dict, ok: bool, orig: Path) -> None:
        neu = self.w / "assets" / self.opt.paket / f"{e['gebaeude']}.png"
        if not (ok and neu.is_file()):
            neu = Path(b["datei"]) if b.get("datei") and not b.get("uebersprungen") else None
        self._vorschau_dateien = {"original": orig / f"{e['gebaeude']}.png", "neu": neu}
        self.lauf["vorschau"] = {"schluessel": f"{int(self.lauf.get('t0', 0) * 1000)}-{i}", "i": i + 1, "n": len(self.lauf["eintraege"]),
                                 "gebaeude": e["gebaeude"], "status": "ok" if ok else "abweichung",
                                 "pixel_gleich": bool(b.get("pixel_gleich_rezept")), "uebersprungen": bool(b.get("uebersprungen")),
                                 "bild": bool(neu and neu.is_file()), "grund": (b.get("fehler") or b.get("grund") or "")[:200]}

    VORSCHAU_MAX = 640   # longest edge of the new image for the page (FLUX delivers over 2000 px; LAN/phone)

    def vorschau_bild(self, art: str, schluessel: str) -> bytes:
        """PNG of the current preview (`original` or `neu`); an outdated key raises ValueError (the page keeps its
        image)."""
        v = self.lauf.get("vorschau")
        f = (getattr(self, "_vorschau_dateien", {}) or {}).get(art)
        if not v or v["schluessel"] != schluessel or f is None or not f.is_file():
            raise ValueError(self.t("srv.nichtgefunden"))
        if art == "original":
            return f.read_bytes()
        from io import BytesIO
        from PIL import Image
        with Image.open(f) as im:
            if max(im.size) <= self.VORSCHAU_MAX:
                return f.read_bytes()
            im.thumbnail((self.VORSCHAU_MAX, self.VORSCHAU_MAX), Image.LANCZOS)
            puffer = BytesIO()
            im.save(puffer, "PNG")
            return puffer.getvalue()

    # ---- Finish
    def modell_behalten(self, behalten: bool) -> dict:
        """Answer "no" removes the model files from the library. For linked files only the link is removed, never the
        target. An existing external ComfyUI (`--comfy-ordner`) is never touched."""
        if self.lauf.get("phase") != "fertig":
            raise ValueError(self.t("u.behalten.erst"))
        entfernt = []
        if not behalten and not self.opt.comfy_ordner:
            entfernt = self.m.modell_entfernen(self.w, modelle.katalog()["modelle"][self.modell])
        self.abschluss = {**self.abschluss, "behalten": behalten, "entfernt": entfernt}
        bibliothek.config_setzen({"modell_behalten": behalten}, self.w)
        return self.abschluss

    def umgebung_entfernen(self) -> dict:
        """Delete the compute environment (Python with PyTorch, ComfyUI without models) and intermediate files
        (`setup.py umgebung_entfernen`); never with an external ComfyUI (`--comfy-ordner`, `--comfy-url`), only after
        the run."""
        if self.lauf.get("phase") != "fertig":
            raise ValueError(self.t("u.behalten.erst"))
        if self.opt.comfy_ordner or self.opt.comfy_url:
            raise ValueError(self.t("u.umgebung.eigen"))
        self.abschluss = {**self.abschluss, "umgebung": self.m.umgebung_entfernen(self.w)}
        self.lauf["umgebung_gb"] = 0.0
        return self.abschluss

    def beschaeftigt(self) -> bool:
        """Return whether something is running that closing the window must not abort (set import, conversion)."""
        return self.set.get("zustand") == "laeuft" or bool(self._faden and self._faden.is_alive())

    def puls(self) -> None:
        if self.waechter:
            self.waechter.puls()

    def spielen(self) -> str:
        """Start the installed game (start file from the imported set or the finished run, no path from the page).
        Only with an installed graphics set, otherwise Return to the Roots would start with an error message.
        Returns the start file."""
        if self.set.get("zustand") == "fertig" and self.set.get("start"):
            start = Path(self.set["start"])
        elif self.lauf.get("phase") == "fertig" and self.lauf.get("start"):
            start = Path(self.lauf["start"])
        else:
            raise ValueError(self.t("u.spielen.keins"))
        if not start.is_file():   # recorded before an update renamed the launcher
            start = spielkopie.start_datei(start.parent) or start
        if not start.is_file() or not spielkopie.grafikset(start.parent):
            raise ValueError(self.t("u.spielen.keins"))
        if os.name == "nt":
            os.startfile(str(start))   # like a double click (RiseFromTheRootsClient.exe or RiseFromTheRoots.bat)
        else:
            subprocess.Popen([str(start)], cwd=start.parent, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
        return str(start)

    def stand(self) -> dict:
        L = dict(self.lauf)
        L.pop("t0", None)
        st = {k: v for k, v in self.set.items() if k != "t0"}
        return {"s2": self.s2, "system": self.system, "lauf": L, "set": st, "abschluss": self.abschluss, "modell": self.modell,
                "bestaetigt": sorted(self.bestaetigt), "rezept": bool(self.rez), "nur": self.opt.nur,
                "kann_rezept": bool(self.rez and self.rez.is_file()), "wahl": self.wahl, "umwandlung_grund": self.umwandlung_grund,
                "experimentell": os.name == "nt",   # local conversion on Windows: not yet proven on real graphics cards
                "durchsuchen": not self.lan and dialog.verfuegbar(), "installation": self.installation_stand()}

    def rezept_text(self) -> str:
        if not self.rez or not self.rez.is_file():
            raise ValueError(self.t("u.rezept.keins"))
        rezept.lesen(self.rez.read_text(encoding="utf-8"))   # only serve what passes the import format
        return self.rez.read_text(encoding="utf-8")


def _handler(c: Setup, token: str | None):
    class H(BaseHTTPRequestHandler):
        server_version = "rfr-setup/1"
        neues_cookie = False

        def log_message(self, fmt, *args):
            pass

        def _senden(self, status: int, body: bytes, typ: str, extra: dict | None = None):
            self.send_response(status)
            self.send_header("Content-Type", typ)
            self.send_header("Content-Length", str(len(body)))
            if "Cache-Control" not in (extra or {}):
                self.send_header("Cache-Control", "no-store")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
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
            p = urllib.parse.urlsplit(self.path).path.strip("/")
            try:
                if p == "":
                    self._senden(200, (OBERFLAECHE / "setup.html").read_bytes(), "text/html; charset=utf-8")
                elif p.startswith("static/") and p[7:] in STATISCH:
                    f, typ = STATISCH[p[7:]]
                    self._senden(200, (OBERFLAECHE / f).read_bytes(), typ)
                elif p == "api/stand":
                    self._j(c.stand())
                elif p == "api/puls":
                    c.puls()
                    self._j({"ok": True})
                elif p == "favicon.ico" and (OBERFLAECHE / "setup" / "favicon.ico").is_file():
                    self._senden(200, (OBERFLAECHE / "setup" / "favicon.ico").read_bytes(), "image/x-icon")
                elif p == "api/texte":
                    self._j(texte.seite(c.sprache))
                elif p == "api/vorschlaege":
                    self._j({"pfade": c.vorschlaege(), "sets": c.set_vorschlaege()})
                elif p == "api/modelle":
                    self._j(c.modellwahl())
                elif p.startswith("api/vorschau/") and p[13:] in ("original", "neu"):
                    v = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get("v", [""])[0]
                    try:
                        bild = c.vorschau_bild(p[13:], v)
                    except ValueError as e:
                        self._j({"ok": False, "fehler": str(e)}, 404)
                        return
                    # the key is part of the URL, so the browser may cache the image (no flicker on redraw)
                    self._senden(200, bild, "image/png", {"Cache-Control": "private, max-age=86400"})
                elif p == "api/rezept":
                    self._senden(200, c.rezept_text().encode(), "text/plain; charset=utf-8",
                                 {"Content-Disposition": 'attachment; filename="rfr-rezept.txt"'})
                else:
                    self._j({"ok": False, "fehler": c.t("srv.nichtgefunden")}, 404)
            except (ValueError, OSError, rezept.RezeptFehler) as e:
                self._j({"ok": False, "fehler": str(e)}, 400)

        def do_POST(self):
            if not self._erlaubt():
                return
            host = (self.headers.get("Origin") or "").split("//")[-1]
            if host and host != self.headers.get("Host"):
                self._j({"ok": False, "fehler": c.t("srv.ursprung")}, 403)
                return
            n = int(self.headers.get("Content-Length") or 0)
            if n > 1 << 16:
                self._j({"ok": False, "fehler": c.t("srv.zugross")}, 413)
                return
            try:
                a = json.loads(self.rfile.read(n) or b"{}")
                p = urllib.parse.urlsplit(self.path).path.strip("/")
                if p == "api/sprache":
                    if not texte.pruefen(a.get("sprache")):
                        raise ValueError(c.t("srv.sprache.ungueltig"))
                    c.sprache = texte.pruefen(a["sprache"])
                    texte.setzen(c.sprache)   # also reasons from the core and console output
                    self._j({"ok": True, "sprache": c.sprache})
                elif p == "api/s2":
                    self._j({"ok": True, **c.s2_einrichten(str(a.get("pfad", "")))})
                elif p == "api/set":
                    c.set_uebernehmen(str(a.get("quelle", "")))
                    self._j({"ok": True})
                elif p == "api/ziel":
                    self._j({"ok": True, **c.ziel_setzen(a.get("ziel"), a.get("startmenue"), a.get("desktop"))})
                elif p == "api/weg":
                    self._j({"ok": True, "wahl": c.weg_waehlen(str(a.get("weg", "")))})
                elif p == "api/durchsuchen":
                    self._j({"ok": True, **c.durchsuchen(str(a.get("art", "")), str(a.get("start", "")))})
                elif p == "api/system":
                    self._j({"ok": True, **c.system_pruefen(a.get("vram_ignorieren"), a.get("weg"))})
                elif p == "api/lizenz":
                    c.lizenz_bestaetigen(str(a.get("modell", "")), bool(a.get("ja")))
                    self._j({"ok": True})
                elif p == "api/start":
                    c.starten(str(a.get("modell", "")))
                    self._j({"ok": True})
                elif p == "api/abbrechen":
                    c.abbrechen()
                    self._j({"ok": True})
                elif p == "api/spielen":
                    self._j({"ok": True, "start": c.spielen()})
                elif p == "api/behalten":
                    self._j({"ok": True, **c.modell_behalten(bool(a.get("behalten")))})
                elif p == "api/umgebung":
                    self._j({"ok": True, **c.umgebung_entfernen()})
                else:
                    self._j({"ok": False, "fehler": c.t("srv.nichtgefunden")}, 404)
            except (ValueError, KeyError, OSError, rezept.RezeptFehler, RuntimeError) as e:
                self._j({"ok": False, "fehler": str(e)}, 400)
    return H


def server(c: Setup, port: int = PORT, host: str = "127.0.0.1", token: str | None = None) -> ThreadingHTTPServer:
    """As in the converter: outside 127.0.0.1 only private addresses, and only with an access key."""
    if host != "127.0.0.1":
        if not privat(host):
            raise ValueError(c.t("srv.lan.privat", host=host))
        if not token:
            raise ValueError(c.t("srv.lan.schluessel"))
    srv = ThreadingHTTPServer((host, port), _handler(c, token))
    srv.daemon_threads = True
    return srv


belegt = fenster.belegt


def laeuft_schon(host: str, port: int) -> bool:
    """Return whether it is a Rise from the Roots setup (response header Server: rfr-setup)."""
    return fenster.laeuft_schon(host, port, "rfr-setup")


def argumente(ap: argparse.ArgumentParser, sp: str = "de") -> None:
    ap.add_argument("--sprache", choices=texte.SPRACHEN, help=texte.t("cli.sprache", sp))
    ap.add_argument("--bibliothek", metavar="DIR", help=texte.t("cli.bibliothek", sp))
    ap.add_argument("--port", type=int, default=PORT, help=texte.t("cli.setup.port", sp))
    ap.add_argument("--lan", action="store_true", help=texte.t("cli.lan", sp))
    ap.add_argument("--s2", default="", help=texte.t("cli.setup.s2", sp))
    ap.add_argument("--nur", type=int, help=texte.t("cli.setup.nur", sp))
    ap.add_argument("--paket", default="rfr_flux")
    ap.add_argument("--rezept", default="")
    ap.add_argument("--promptdb", default="")
    ap.add_argument("--backend", default="auto", choices=["auto", "rocm", "cuda", "cpu"])
    ap.add_argument("--modelle-von", default="")
    ap.add_argument("--modell-quelle", default="")
    ap.add_argument("--comfy-ordner", default="")
    ap.add_argument("--comfy-python", default="")
    ap.add_argument("--comfy-url", default="")
    ap.add_argument("--ohne-boden", action="store_true", help=texte.t("cli.sp.ohne-boden", sp))
    ap.add_argument("--vram-ignorieren", action="store_true", help=texte.t("cli.sp.vram-ignorieren", sp))
    ap.add_argument("--ram-ignorieren", action="store_true", help=texte.t("cli.sp.ram-ignorieren", sp))
    ap.add_argument("--rttr", default="", help=texte.t("cli.setup.rttr", sp))
    ap.add_argument("--spiel", default="", help=texte.t("cli.setup.spiel", sp))
    ap.add_argument("--ziel", default="", help=texte.t("cli.sp.ziel", sp))
    ap.add_argument("--verknuepfungen", default=None, help=texte.t("cli.sp.verknuepfungen", sp))
    ap.add_argument("--browser", action="store_true", help=texte.t("cli.setup.browser", sp))


def main(argv: list[str] | None = None) -> int:
    sp = texte.erkennen(texte.aus_argumenten(argv))
    ap = argparse.ArgumentParser(prog="python -m kern_rfr.setup_ui", description=texte.t("cli.setup.beschreibung", sp))
    argumente(ap, sp)
    a = ap.parse_args(argv)
    w = Path(a.bibliothek).expanduser().resolve() if a.bibliothek else None
    opt = Optionen(**{k: getattr(a, k) for k in ("s2", "nur", "paket", "rezept", "promptdb", "backend", "modelle_von", "modell_quelle",
                                                  "comfy_ordner", "comfy_python", "comfy_url", "rttr", "spiel", "ziel", "verknuepfungen",
                                                  "ohne_boden", "vram_ignorieren", "ram_ignorieren")})
    texte.setzen(sp)
    c = Setup(w, opt, sp)
    if a.lan:
        host = lan_adresse()
        if not host:
            print(texte.t("srv.lan.keine", sp), file=sys.stderr)
            return 2
        f = c.p["wurzel"] / "setup-lan-token"
        token = f.read_text(encoding="utf-8").strip() if f.is_file() and len(f.read_text(encoding="utf-8").strip()) >= 16 else secrets.token_urlsafe(16)
        f.write_text(token + "\n", encoding="utf-8")
        f.chmod(0o600)
    else:
        host, token = "127.0.0.1", None
    c.lan = bool(a.lan)
    if belegt(host, a.port):
        if a.browser and laeuft_schon(host, a.port):   # second double click: just bring the open setup back to front
            print(texte.t("cli.setup.schon", sp, port=a.port), flush=True)
            fenster.oeffnen(f"http://{host}:{a.port}/", c.m.basis.ARBEIT / "fenster")
            return 0
        if not a.browser:
            print(texte.t("cli.setup.belegt", sp, port=a.port), file=sys.stderr)
            return 2
        a.port = 0   # another service on the port: let the system pick a free one
    srv = server(c, a.port, host, token)
    a.port = srv.server_address[1]
    url = f"http://{host}:{a.port}/" + (f"?t={token}" if token else "")
    print(texte.t("cli.setup.url", sp, url=url), flush=True)
    if a.browser:   # double click (RiseFromTheRootsSetup.exe): own window, the server ends with it
        print(texte.t("cli.setup.offen", sp), flush=True)
        c.waechter = fenster.Waechter(fenster.oeffnen(url, c.m.basis.ARBEIT / "fenster"), c.beschaeftigt)

        def beenden(grund):
            print(texte.t("cli.setup.ende", sp, grund=grund), flush=True)
            srv.shutdown()
        c.waechter.laufen(beenden)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
