"""Dedicated app window for the setup UI.

A Chromium-based browser in app mode (`--app=URL`) shows the page without tabs and address bar: on Windows Edge
(always present on Windows 10 and 11), else Chrome or Chromium; on Linux Chromium, Chrome or Edge if installed. A
separate profile folder (`--user-data-dir`) starts a separate browser process that does not touch any user profile and
exits when the window closes. Without such a browser the page opens in the default browser.

`Waechter` stops the server when the window is closed: the app window process exits or, with the default browser, the
page stops sending heartbeats (`/api/puls`). A running job (set deployment, conversion) keeps the server alive."""
from __future__ import annotations

import http.client
import os
import re
import shutil
import socket
import subprocess
import threading
import time
import webbrowser
from pathlib import Path

GROESSE = (1180, 860)   # preferred window size in logical pixels (DIP, as Chromium's --window-size)
# The window adapts to the available screen area excluding the taskbar. Full HD at 125 % is 1536×864 logical, at 150 %
# 1280×720, the Steam Deck 1280×800; the page scrolls its content, header and footer stay visible (setup.css).
RAND = 16                  # distance of the window to the edge of the available area
UNBEKANNT = (1100, 640)    # available area unknown (Linux without xrandr): fits the Deck and Full HD at 150 %
LEISTE_LINUX = 44          # height of the Linux panel (KDE/Steam Deck 44, GNOME 32), unknown to xrandr
# Edge and Chrome throttle timers in hidden windows to once per minute: the page heartbeat (every 10 s) then arrives at
# most once a minute, so the timeout must be longer.
PULS_FRIST = 150.0
ERSTER_PULS_FRIST = 600.0   # if no page opens at all (no browser), the server exits after 10 minutes
APP_GNADE = 5.0              # if the app window exits sooner, it handed over to a running browser: the heartbeat applies then


def kandidaten_windows(env: dict | None = None) -> list[Path]:
    env = os.environ if env is None else env
    wurzeln = [env.get(k) for k in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
    rel = [Path("Microsoft/Edge/Application/msedge.exe"), Path("Google/Chrome/Application/chrome.exe"),
           Path("Chromium/Application/chrome.exe")]
    return [Path(w) / r for r in rel for w in wurzeln if w]   # Edge before Chrome before Chromium


LINUX = ("chromium-browser", "chromium", "google-chrome", "google-chrome-stable", "microsoft-edge", "microsoft-edge-stable")


def browser_finden(plattform: str | None = None, env: dict | None = None, which=shutil.which) -> Path | None:
    """Chromium-based browser with app mode, or None."""
    if (plattform or os.name) == "nt":
        return next((p for p in kandidaten_windows(env) if p.is_file()), None)
    return next((Path(w) for n in LINUX if (w := which(n))), None)


def _flaeche_windows() -> tuple[int, int, int, int] | None:
    """Work area of the primary screen excluding the taskbar (SPI_GETWORKAREA) in DIP. A DPI-unaware process gets
    scaled values and 96 dpi, a DPI-aware one physical pixels and the real dpi; both divide to the same result."""
    import ctypes
    from ctypes import wintypes
    r = wintypes.RECT()
    u, g = ctypes.windll.user32, ctypes.windll.gdi32
    if not u.SystemParametersInfoW(0x0030, 0, ctypes.byref(r), 0):
        return None
    dc = u.GetDC(0)
    try:
        dpi = g.GetDeviceCaps(dc, 88) or 96   # LOGPIXELSX
    finally:
        u.ReleaseDC(0, dc)
    s = dpi / 96
    return round(r.left / s), round(r.top / s), round((r.right - r.left) / s), round((r.bottom - r.top) / s)


def flaeche_aus_xrandr(text: str) -> tuple[int, int, int, int] | None:
    """Primary screen from `xrandr --current` (line "connected primary 1280x800+0+0", else the first connected one),
    minus the panel at the bottom."""
    treffer = re.findall(r" connected( primary)? (\d+)x(\d+)\+(\d+)\+(\d+)", text)
    if not treffer:
        return None
    _, w, h, x, y = next((t for t in treffer if t[0]), treffer[0])
    return int(x), int(y), int(w), int(h) - LEISTE_LINUX


def arbeitsflaeche(plattform: str | None = None, run=subprocess.run) -> tuple[int, int, int, int] | None:
    """Available screen area (x, y, width, height) in logical pixels, or None if it cannot be determined."""
    try:
        if (plattform or os.name) == "nt":
            return _flaeche_windows()
        r = run(["xrandr", "--current"], capture_output=True, text=True, timeout=5)
        return flaeche_aus_xrandr(r.stdout) if r.returncode == 0 else None
    except (OSError, AttributeError, ValueError, subprocess.SubprocessError):
        return None


def groesse_fuer(flaeche: tuple[int, int, int, int] | None) -> tuple[int, int, int, int]:
    """Window (x, y, width, height): at most `GROESSE`, else the available area minus `RAND`, centred."""
    if flaeche is None:
        return -1, -1, *UNBEKANNT
    x, y, fw, fh = flaeche
    w = min(GROESSE[0], max(fw - 2 * RAND, min(640, fw)))
    h = min(GROESSE[1], max(fh - 2 * RAND, min(480, fh)))
    return x + (fw - w) // 2, y + (fh - h) // 2, w, h


def befehl(exe: Path, url: str, profil: Path, fenster: tuple[int, int, int, int] | None = None) -> list[str]:
    x, y, w, h = fenster or (-1, -1, *GROESSE)
    lage = [f"--window-position={x},{y}"] if x >= 0 and y >= 0 else []
    return [str(exe), f"--app={url}", f"--user-data-dir={profil}", f"--window-size={w},{h}", *lage,
            "--no-first-run", "--no-default-browser-check", "--disable-sync"]


def oeffnen(url: str, profil: Path, plattform: str | None = None) -> subprocess.Popen | None:
    """Start the app window (returns the process) or, without a suitable browser, open the default browser (returns None)."""
    exe = browser_finden(plattform)
    if exe is not None:
        try:
            profil.mkdir(parents=True, exist_ok=True)
            return subprocess.Popen(befehl(exe, url, profil, groesse_fuer(arbeitsflaeche(plattform))), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL)
        except OSError:
            pass
    webbrowser.open(url)
    return None


def belegt(host: str, port: int) -> bool:
    """Return whether something already listens on host:port (checked before binding: Windows allows a second bind
    with SO_REUSEADDR)."""
    try:
        with socket.create_connection((host, port), timeout=1):
            return True
    except OSError:
        return False


def laeuft_schon(host: str, port: int, kennung: str) -> bool:
    """Return whether the service on host:port identifies itself as `kennung` (response header Server)."""
    k = http.client.HTTPConnection(host, port, timeout=3)   # local machine only: no download, not via netz
    try:
        k.request("GET", "/api/texte")
        return (k.getresponse().getheader("Server") or "").startswith(kennung)
    except (OSError, ValueError, http.client.HTTPException):
        return False
    finally:
        k.close()


class Waechter:
    """Decides when the setup server may exit. `beschaeftigt()` returns True while a job must not be interrupted.
    `pruefen(jetzt)` is pure (time as argument) and therefore testable without waiting."""

    def __init__(self, fenster: subprocess.Popen | None, beschaeftigt=lambda: False, uhr=time.monotonic):
        self.fenster, self.beschaeftigt, self.uhr = fenster, beschaeftigt, uhr
        self.start = uhr()
        self.puls_zeit: float | None = None
        self.fenster_ende: float | None = None

    def puls(self) -> None:
        self.puls_zeit = self.uhr()

    def pruefen(self, jetzt: float | None = None) -> str | None:
        """Returns the reason to exit, or None."""
        jetzt = self.uhr() if jetzt is None else jetzt
        if self.fenster is not None and self.fenster_ende is None and self.fenster.poll() is not None:
            self.fenster_ende = jetzt
        if self.beschaeftigt():
            return None
        if self.fenster_ende is not None and self.fenster_ende - self.start >= APP_GNADE:
            if self.puls_zeit is None or self.puls_zeit <= self.fenster_ende:
                return "fenster"   # app window closed
        if self.puls_zeit is None:
            return "keine-seite" if jetzt - self.start > ERSTER_PULS_FRIST else None
        return "puls" if jetzt - self.puls_zeit > PULS_FRIST else None

    def laufen(self, beenden, takt: float = 2.0) -> threading.Thread:
        """Check in the background and call `beenden(grund)` once."""
        def schleife():
            while True:
                time.sleep(takt)
                if (grund := self.pruefen()) is not None:
                    beenden(grund)
                    return
        t = threading.Thread(target=schleife, daemon=True)
        t.start()
        return t
