"""ComfyUI service for the asset converter: use a running instance, otherwise start the setup's own.

Order: `RFR_COMFY_URL` (then only this address, never an own start), the own instance if already started, ComfyUI on
the default port 8188, then on the setup port (8197). If none responds, the converter starts ComfyUI from the setup's
environment in the library, with the same code and options as the setup (`comfyui.dienst_starten`, state file
`comfyui-dienst.json`). It stops its own process after `leerlauf` seconds without a job and when the converter exits,
never foreign ones. If the environment is missing (never set up or removed by the setup), it explains how to restore it."""
import os
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from kern_rfr import bibliothek, texte
from kern_rfr.backend import comfyui

LEERLAUF = 600   # s without a job before the own ComfyUI exits (frees VRAM and RAM); the next job starts it again
TAKT = 15        # s between idle checks
FRIST = 300      # s until ComfyUI must respond, as in the setup


def setup_befehl() -> str:
    """Start command of the setup: the starter of the release package, in a source checkout the script itself."""
    wurzel = Path(__file__).resolve().parents[2]
    if not (wurzel / "setup").is_dir() and (wurzel / "release" / "setup.py").is_file():
        return "python release\\setup.py" if os.name == "nt" else "python3 release/setup.py"
    return "setup.bat" if os.name == "nt" else "./setup.sh"


class Dienst:
    """State: `phase` aus | startet | eigen (started by us) | fremd (already running). Thread-safe: start and stop
    happen under a lock, jobs are counted via `auftrag()`."""

    def __init__(self, wurzel: Path, t=None, log=print, leerlauf: float = LEERLAUF, takt: float = TAKT,
                 standard_url: str = comfyui.STANDARD_URL, port: int = comfyui.DIENST_PORT, frist: float = FRIST):
        self.w = Path(wurzel)
        self.t = t or (lambda k, **werte: texte.m(k, **werte))
        self.log = log
        self.leerlauf, self.takt, self.standard_url, self.port, self.frist = leerlauf, takt, standard_url, port, frist
        self.p = None
        self.be = None
        self.phase = "aus"
        self.t0 = 0.0
        self.bilder = 0        # finished images since our own start (0: the first one loads the model)
        self.aktiv = 0
        self.zuletzt = time.monotonic()
        self.ende = False
        self._sperre = threading.Lock()
        self._zaehler = threading.Lock()
        self._waechter: threading.Thread | None = None

    # ---- Queries
    def url(self) -> str:
        return os.environ.get("RFR_COMFY_URL", "").strip()

    def eigen_laeuft(self) -> bool:
        return self.p is not None and self.p.poll() is None

    def vorhanden(self):
        """Responding ComfyUI without starting one (order: see module docstring). Returns ComfyUI or None."""
        if self.url():
            be = comfyui.ComfyUI(self.url())
            return be if be.lebt() else None
        if self.eigen_laeuft() and self.be is not None:
            return self.be
        for u in (self.standard_url, f"http://127.0.0.1:{self.port}"):
            be = comfyui.ComfyUI(u)
            if be.lebt():
                return be
        return None

    def umgebung(self) -> dict | None:
        return comfyui.dienst_lesen(self.w)

    def _fehlt(self) -> str:
        """How to recover when nothing responds and nothing can be started."""
        if self.url():
            return self.t("c.comfy.url.tot", url=self.url())
        schluessel = "c.umgebung.entfernt" if bibliothek.config(self.w).get("umgebung_entfernt") else "c.umgebung.fehlt"
        return self.t(schluessel, befehl=setup_befehl())

    def pruefen(self) -> None:
        """Before a job, fast and without starting: ValueError with recovery hint if no ComfyUI responds and none can be
        started."""
        if self.phase == "startet" or self.vorhanden() is not None:
            return
        if self.url() or self.umgebung() is None:
            raise ValueError(self._fehlt())

    def hinweis(self) -> str:
        """Line shown at converter start: which backend will be used."""
        if self.url():
            return self.t("cli.conv.comfy.url", url=self.url())
        d = self.umgebung()
        if d is not None:
            return self.t("cli.conv.comfy.eigen", ordner=d["ordner"], port=self.port, min=round(self.leerlauf / 60))
        return self._fehlt() + " " + self.t("cli.conv.comfy")

    def sekunden(self) -> int:
        return int(time.monotonic() - self.t0) if self.phase == "startet" else 0

    def modell_laedt(self) -> bool:
        """Own ComfyUI freshly started and no image finished yet: the first image loads the model (slow)."""
        return self.phase == "eigen" and self.bilder == 0

    # ---- Jobs
    @contextmanager
    def auftrag(self):
        """A job is running: while active, the own ComfyUI is not stopped for idleness."""
        with self._zaehler:
            self.aktiv += 1
        try:
            yield
        finally:
            with self._zaehler:
                self.aktiv -= 1
                self.zuletzt = time.monotonic()

    def bild_fertig(self) -> None:
        self.bilder += 1

    def holen(self):
        """Backend for a job. Starts the own ComfyUI if none responds and waits up to `frist` s for it. ValueError with a
        message if that fails."""
        with self._sperre:
            if self.ende:
                raise ValueError(self.t("c.comfy.ende"))
            be = self.vorhanden()
            if be is not None:
                if not self.eigen_laeuft() and self.phase != "fremd":
                    self.phase = "fremd"
                    self.log(self.t("dienst.fremd", url=be.url))
                return be
            d = None if self.url() else self.umgebung()
            if d is None:
                raise ValueError(self._fehlt())
            self.p, self.be, self.bilder = None, None, 0
            self.phase, self.t0 = "startet", time.monotonic()
            log_datei = self.w / "comfyui.log"
            self.log(self.t("dienst.start", ordner=d["ordner"], port=self.port, datei=log_datei))
            try:
                p, be = comfyui.dienst_starten(d["ordner"], d["python"], log_datei, self.frist, d["backend"], d["vram_gb"],
                                               port=self.port, log=self.log, gestartet=lambda q: setattr(self, "p", q))
            except SystemExit as e:   # ComfyUI exited or did not respond; the process has already been stopped
                self.p, self.phase = None, "aus"
                raise ValueError(str(e)) from None
            except BaseException:
                self.p, self.phase = None, "aus"
                raise
            if self.ende:   # the converter exited during startup
                comfyui.beenden(p)
                self.p, self.phase = None, "aus"
                raise ValueError(self.t("c.comfy.ende"))
            self.p, self.be, self.phase = p, be, "eigen"
            self.log(self.t("dienst.bereit", s=time.monotonic() - self.t0))
            self._waechter_starten()
            return be

    # ---- Shutdown
    def _stoppen(self, schluessel: str, **werte) -> bool:
        p = self.p
        self.p, self.be = None, None
        if self.phase in ("eigen", "startet"):
            self.phase = "aus"
        if p is None or p.poll() is not None:
            return False
        comfyui.beenden(p)
        self.log(self.t(schluessel, **werte))
        return True

    def beenden(self) -> bool:
        """Converter exit: stop only the own process (even mid-start) and start no new one.
        Returns True if a process was stopped."""
        self.ende = True
        return self._stoppen("dienst.ende.converter")

    def leerlauf_pruefen(self) -> bool:
        """Stop the own ComfyUI if it has been idle longer than `leerlauf`. Returns True if stopped."""
        if not self._sperre.acquire(blocking=False):   # startup in progress
            return False
        try:
            if self.phase == "eigen" and not self.eigen_laeuft():   # crashed: the next job starts a new one
                self.p, self.be, self.phase = None, None, "aus"
                return False
            with self._zaehler:
                still = self.aktiv == 0 and time.monotonic() - self.zuletzt >= self.leerlauf
            if self.phase != "eigen" or not still:
                return False
            return self._stoppen("dienst.ende.leerlauf", min=round(self.leerlauf / 60))
        finally:
            self._sperre.release()

    def _waechter_starten(self) -> None:
        if self._waechter is not None and self._waechter.is_alive():
            return

        def lauf():
            while not self.ende and self.phase == "eigen":
                time.sleep(self.takt)
                self.leerlauf_pruefen()
        self._waechter = threading.Thread(target=lauf, daemon=True, name="comfyui-leerlauf")
        self._waechter.start()
