"""Start menu entry and desktop shortcut for the installed game.

Both without admin rights, for the current user only, with exactly one file of fixed name per location: running the
setup again overwrites it (pointing to the new location), nothing is duplicated. Unticking an option removes the file.

- Windows: `Rise from the Roots.lnk` in the user's start menu (known folder "Programs", `%APPDATA%\\Microsoft\\Windows\\
  Start Menu\\Programs`) and on the desktop (known folder "Desktop", follows a OneDrive redirection). PowerShell writes
  the .lnk via WScript.Shell; all paths are passed as environment variables (spaces, non-ASCII characters, quotes).
  Target `RiseFromTheRootsClient.exe`, working directory the game folder, icon from the exe.
- Linux (including Steam Deck desktop mode): `rise-from-the-roots.desktop` in `$XDG_DATA_HOME/applications` and on the
  desktop (`xdg-user-dir DESKTOP`), Exec pointing to `RiseFromTheRoots.sh` quoted per the Desktop Entry Specification,
  icon `rfr-symbol.png` in the game folder (from `window_icon.bmp`, else the theme icon "applications-games").

After an update, `nachziehen` rewrites existing Linux entries of the game folder that still point to an earlier
launcher name, and after the move from an earlier release layout the shortcuts of the old game folder."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

from kern_rfr import spiel as spielkopie
from kern_rfr import texte

NAME = "Rise from the Roots"
LNK = NAME + ".lnk"
DESKTOP_DATEI = "rise-from-the-roots.desktop"
SYMBOL_PNG = "rfr-symbol.png"
ARTEN = ("startmenue", "desktop")
ART_TEXT = {"startmenue": "vk.art.startmenue", "desktop": "vk.art.desktop"}

PS_SKRIPT = ("$ErrorActionPreference = 'Stop'; $s = New-Object -ComObject WScript.Shell; $l = $s.CreateShortcut($env:RFR_LNK); "
             "$l.TargetPath = $env:RFR_ZIEL; $l.WorkingDirectory = $env:RFR_ORDNER; $l.IconLocation = $env:RFR_SYMBOL + ',0'; "
             "$l.Description = $env:RFR_TEXT; $l.Save()")


# ---- Locations
def _known_folder(guid: str) -> Path | None:
    """SHGetKnownFolderPath (shell32) via ctypes; works in the embedded Python without pywin32."""
    import ctypes
    import uuid
    from ctypes import wintypes

    class GUID(ctypes.Structure):
        _fields_ = [("d1", wintypes.DWORD), ("d2", wintypes.WORD), ("d3", wintypes.WORD), ("d4", ctypes.c_ubyte * 8)]
    u = uuid.UUID(guid)
    g = GUID(u.fields[0], u.fields[1], u.fields[2], (ctypes.c_ubyte * 8)(*u.bytes[8:]))
    p = ctypes.c_wchar_p()
    if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(g), 0x8000, None, ctypes.byref(p)) != 0:   # KF_FLAG_CREATE
        return None
    try:
        return Path(p.value)
    finally:
        ctypes.windll.ole32.CoTaskMemFree(p)


FOLDERID = {"startmenue": "{A77F5D77-2E2B-44C3-A6A2-ABA601054A51}", "desktop": "{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}"}


def _xdg_desktop(env: dict, home: Path, run) -> Path | None:
    try:
        r = run(["xdg-user-dir", "DESKTOP"], capture_output=True, text=True, timeout=5)
        p = Path(r.stdout.strip()) if r.returncode == 0 and r.stdout.strip() else None
    except (OSError, subprocess.SubprocessError):
        p = None
    if p is None:   # without xdg-user-dir: read user-dirs.dirs directly, else ~/Desktop
        cfg = Path(env.get("XDG_CONFIG_HOME") or home / ".config") / "user-dirs.dirs"
        try:
            for z in cfg.read_text(encoding="utf-8").splitlines():
                if z.startswith("XDG_DESKTOP_DIR="):
                    p = Path(z.split("=", 1)[1].strip().strip('"').replace("$HOME", str(home)))
        except OSError:
            pass
    p = p or home / "Desktop"
    return p if p != home and p.is_dir() else None   # xdg-user-dir returns $HOME if there is no desktop


def orte(plattform: str | None = None, env: dict | None = None, home: Path | None = None, run=subprocess.run) -> dict:
    """{"startmenue": folder, "desktop": folder} (None where absent)."""
    env = os.environ if env is None else env
    home = Path(home) if home else Path.home()
    if (plattform or os.name) == "nt":
        out = {}
        for art in ARTEN:
            try:
                out[art] = _known_folder(FOLDERID[art])
            except (OSError, AttributeError, ValueError):
                out[art] = None
        if out["startmenue"] is None and env.get("APPDATA"):
            out["startmenue"] = Path(env["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
        return out
    return {"startmenue": Path(env.get("XDG_DATA_HOME") or home / ".local" / "share") / "applications",
            "desktop": _xdg_desktop(env, home, run)}


# ---- Linux: .desktop
def exec_wert(pfad: Path) -> str:
    """Path as an argument of the Exec line: in double quotes with " ` $ \\ escaped by backslash, then every backslash
    doubled again for the string value of the file (Desktop Entry Specification, "The Exec key")."""
    s = str(pfad)
    for z in ("\\", '"', "`", "$"):
        s = s.replace(z, "\\" + z)
    return ('"' + s + '"').replace("\\", "\\\\").replace("%", "%%")


def _wert(s: str) -> str:
    return str(s).replace("\\", "\\\\").replace("\n", "\\n")


def desktop_eintrag(start: Path, ordner: Path, symbol: str, kommentar: str) -> str:
    return ("[Desktop Entry]\nType=Application\nVersion=1.0\n"
            f"Name={NAME}\nComment={_wert(kommentar)}\nExec={exec_wert(start)}\nPath={_wert(ordner)}\n"
            f"Icon={_wert(symbol)}\nTerminal=false\nCategories=Game;StrategyGame;\nStartupNotify=true\n")


def _symbol_linux(spiel: Path) -> str:
    """Menu PNG from the game window icon (Pillow is always available in the setup), else the theme icon."""
    png = spiel / SYMBOL_PNG
    for bmp in (spiel / "window_icon.bmp", spiel / "bin" / "window_icon.bmp"):
        if bmp.is_file():
            try:
                from PIL import Image
                Image.open(bmp).convert("RGBA").save(png)
                return str(png)
            except (OSError, ValueError):
                break
    return str(png) if png.is_file() else "applications-games"


# ---- Create and remove
def setzen(spiel: Path, wahl: dict, plattform: str | None = None, env: dict | None = None, home: Path | None = None,
           run=subprocess.run, orte_=None) -> dict:
    """Create or remove shortcuts according to `wahl` {"startmenue": bool, "desktop": bool}.
    Returns {art: {"pfad": str, "status": "angelegt"|"entfernt"|"fehlt"|"fehler", "fehler": str}}. Never raises."""
    nt = (plattform or os.name) == "nt"
    spiel = Path(spiel)
    start = spielkopie.start_datei(spiel, "nt" if nt else "posix")
    o = orte_ if orte_ is not None else orte(plattform, env, home, run)
    out = {}
    for art in ARTEN:
        ordner = o.get(art)
        if ordner is None and not wahl.get(art):
            out[art] = {"pfad": "", "status": "aus", "fehler": ""}
            continue
        if ordner is None:
            out[art] = {"pfad": "", "status": "fehlt", "fehler": texte.m("vk.kein_ort")}
            continue
        datei = Path(ordner) / (LNK if nt else DESKTOP_DATEI)
        try:
            if not wahl.get(art):
                if datei.is_file():
                    datei.unlink()
                    out[art] = {"pfad": str(datei), "status": "entfernt", "fehler": ""}
                else:
                    out[art] = {"pfad": "", "status": "aus", "fehler": ""}
                continue
            if start is None:
                raise OSError(texte.m("vk.kein_spiel", ordner=spiel))
            Path(ordner).mkdir(parents=True, exist_ok=True)
            if nt:
                e = {**(os.environ if env is None else env), "RFR_LNK": str(datei), "RFR_ZIEL": str(start),
                     "RFR_ORDNER": str(spiel), "RFR_SYMBOL": str(start), "RFR_TEXT": texte.m("vk.kommentar")}
                r = run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", PS_SKRIPT],
                        env=e, capture_output=True, text=True, timeout=60,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                if r.returncode != 0:
                    raise OSError((r.stderr or r.stdout or "").strip()[:300] or f"powershell rc {r.returncode}")
            else:
                neu = datei.with_name(datei.name + ".neu")
                neu.write_text(desktop_eintrag(start, spiel, _symbol_linux(spiel), texte.m("vk.kommentar")), encoding="utf-8")
                neu.chmod(0o755)   # KDE and GNOME launch desktop files on the desktop only if executable
                os.replace(neu, datei)
                if art == "desktop":   # GNOME: mark as trusted, else it asks on first launch; irrelevant without gio
                    try:
                        run(["gio", "set", str(datei), "metadata::trusted", "true"], capture_output=True, timeout=5)
                    except (OSError, subprocess.SubprocessError):
                        pass
            out[art] = {"pfad": str(datei), "status": "angelegt", "fehler": ""}
        except (OSError, subprocess.SubprocessError) as e:
            out[art] = {"pfad": str(datei), "status": "fehler", "fehler": str(e)}
    return out


PS_LESEN = "$s = New-Object -ComObject WScript.Shell; $s.CreateShortcut($env:RFR_LNK).TargetPath"


def lnk_ziel(datei: Path, env: dict | None = None, run=subprocess.run) -> str:
    """Target of a Windows shortcut (read via WScript.Shell), "" if unreadable."""
    try:
        r = run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", PS_LESEN],
                env={**(os.environ if env is None else env), "RFR_LNK": str(datei)}, capture_output=True, text=True,
                timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return r.stdout.strip() if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def _in(pfad: str, ordner: Path, nt: bool) -> bool:
    """`pfad` is `ordner` or lies below it (Windows: case-insensitive, either slash)."""
    a, b = (pfad.lower().replace("/", "\\"), str(ordner).lower().replace("/", "\\")) if nt else (pfad, str(ordner))
    sep = "\\" if nt else "/"
    return a == b or a.startswith(b.rstrip(sep) + sep)


def nachziehen(spiel: Path, plattform: str | None = None, env: dict | None = None, home: Path | None = None,
               run=subprocess.run, orte_=None, frueher: Path | None = None) -> dict:
    """Rewrite existing shortcuts of the game folder `spiel` that no longer start the current launcher: Linux .desktop
    files (same `Path=`) whose Exec is not the current launcher, e.g. after an update renamed it. With `frueher` (the
    game folder of an earlier release layout) also .desktop files with that `Path=` and, on Windows, shortcuts whose
    target lies in `frueher`; they then point to `spiel`. Other entries are left alone. Returns the report of `setzen`
    for the rewritten files only. Never raises."""
    nt = (plattform or os.name) == "nt"
    if nt and frueher is None:   # Windows shortcuts point to the exe, whose name does not change
        return {}
    spiel = Path(spiel)
    start = spielkopie.start_datei(spiel, "nt" if nt else "posix")
    o = orte_ if orte_ is not None else orte(plattform, env, home, run)
    veraltet = {}
    for art in ARTEN:
        datei = Path(o[art]) / (LNK if nt else DESKTOP_DATEI) if o.get(art) else None
        if datei is None or not datei.is_file():
            continue
        if nt:
            if _in(lnk_ziel(datei, env, run), frueher, True):
                veraltet[art] = o[art]
            continue
        try:
            text = datei.read_text(encoding="utf-8").splitlines()
        except (OSError, ValueError):
            continue
        if (frueher is not None and f"Path={_wert(frueher)}" in text) or (
                f"Path={_wert(spiel)}" in text and (start is None or f"Exec={exec_wert(start)}" not in text)):
            veraltet[art] = o[art]
    if not veraltet:
        return {}
    bericht = setzen(spiel, dict.fromkeys(veraltet, True), "nt" if nt else "posix", env, home, run,
                     {art: veraltet.get(art) for art in ARTEN})
    return {art: b for art, b in bericht.items() if art in veraltet}


def zeilen(bericht: dict) -> list[str]:
    """Log lines for the report of `setzen`."""
    out = []
    status = {"angelegt": "vk.angelegt", "entfernt": "vk.entfernt", "fehler": "vk.fehler", "fehlt": "vk.fehler"}
    for art, b in bericht.items():
        if b["status"] in status:
            out.append(texte.m(status[b["status"]], art=texte.m(ART_TEXT[art]), pfad=b["pfad"], fehler=b["fehler"]))
    return out
