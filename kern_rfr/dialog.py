"""Native file dialog for the setup UI ("Browse…" for the game folder and the graphics set).

An HTML file input does not expose the full path, so the local server opens the system dialog: on Windows via
comdlg32/shell32 through ctypes (available in the embedded Python, no tkinter), else PowerShell with
System.Windows.Forms; on Linux via kdialog (KDE first), zenity or tkinter in a separate process. If none is available
(no display, nothing installed, UI used over the LAN), `KeinDialog` is raised and the page keeps the text field.
`waehlen` returns the path, "" on cancel."""
import importlib.util
import os
import shutil
import subprocess
import sys
import threading

from . import netz

ARTEN = ("ordner", "zip")
FRIST = 900   # maximum time in seconds an open dialog waits
_SPERRE = threading.Lock()


class KeinDialog(Exception):
    """No file dialog available: the page uses the text field."""


def verfuegbar(plattform: str | None = None, umgebung: dict | None = None) -> bool:
    """Whether a file dialog is available (always on Windows; on Linux with a display and kdialog, zenity or tkinter)."""
    if (plattform or os.name) == "nt":
        return True
    return bool(_linux_wege(umgebung))


def _linux_wege(umgebung: dict | None = None) -> list[str]:
    u = os.environ if umgebung is None else umgebung
    if not (u.get("DISPLAY") or u.get("WAYLAND_DISPLAY")):
        return []
    pfad = u.get("PATH", os.defpath)
    wege = [w for w in ("kdialog", "zenity") if shutil.which(w, path=pfad)]
    if "KDE" not in (u.get("XDG_CURRENT_DESKTOP") or "").upper():
        wege.reverse()   # outside KDE prefer zenity (GTK)
    if importlib.util.find_spec("tkinter") is not None:
        wege.append("tkinter")
    return wege


def linux_befehl(weg: str, art: str, start: str, titel: str, filter_text: str = "") -> list[str]:
    """Command line for kdialog, zenity or tkinter (separate process, prints the path to stdout)."""
    start = start or os.path.expanduser("~")
    if weg == "kdialog":
        return (["kdialog", "--title", titel, "--getexistingdirectory", start] if art == "ordner"
                else ["kdialog", "--title", titel, "--getopenfilename", start, f"*.zip|{filter_text or 'zip'}"])
    if weg == "zenity":
        b = ["zenity", "--file-selection", f"--title={titel}"]
        if art == "ordner":
            return [*b, "--directory", f"--filename={start.rstrip('/')}/"]
        return [*b, f"--filename={start}", f"--file-filter={filter_text or 'zip'} | *.zip *.ZIP", "--file-filter=* | *"]
    skript = ("import sys, tkinter as tk\nfrom tkinter import filedialog as fd\nr = tk.Tk(); r.withdraw(); r.attributes('-topmost', True)\n"
              "a, s, t = sys.argv[1:4]\n"
              "p = fd.askdirectory(initialdir=s, title=t, parent=r) if a == 'ordner' else "
              "fd.askopenfilename(initialdir=s, title=t, parent=r, filetypes=[('zip', '*.zip'), ('*', '*')])\n"
              "print(p or '')\n")
    return [sys.executable, "-c", skript, art, start, titel]


def _linux(art: str, start: str, titel: str, filter_text: str) -> str:
    for weg in _linux_wege():
        try:
            r = subprocess.run(linux_befehl(weg, art, start, titel, filter_text), capture_output=True, text=True, timeout=FRIST,
                               stdin=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired):
            continue
        if r.returncode == 0:
            return r.stdout.strip().splitlines()[-1] if r.stdout.strip() else ""
        if r.returncode == 1 and weg in ("kdialog", "zenity"):   # cancelled
            return ""
    raise KeinDialog("kein Auswahlfenster (kdialog, zenity oder tkinter)")


# ---- Windows
def _win_ctypes(art: str, start: str, titel: str, filter_text: str) -> str:
    import ctypes
    from ctypes import wintypes as w
    user32, ole32, shell32, comdlg32 = ctypes.windll.user32, ctypes.windll.ole32, ctypes.windll.shell32, ctypes.windll.comdlg32
    user32.CreateWindowExW.restype = w.HWND
    user32.CreateWindowExW.argtypes = [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                       w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID]
    user32.SendMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
    shell32.SHBrowseForFolderW.restype = ctypes.c_void_p
    shell32.SHGetPathFromIDListW.argtypes = [ctypes.c_void_p, w.LPWSTR]
    ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
    ole32.CoInitializeEx(None, 2)   # COINIT_APARTMENTTHREADED: the dialogs need COM on their own thread
    # Owner: an invisible topmost window in the screen centre, so the dialog does not open behind the setup window
    # (Edge); the server process is not in the foreground and may not bring itself to the front
    x, y = user32.GetSystemMetrics(0) // 2 - 300, user32.GetSystemMetrics(1) // 2 - 220
    besitzer = user32.CreateWindowExW(0x00000008 | 0x00000080, "STATIC", titel, 0x80000000, x, y, 0, 0, None, None, None, None)
    try:
        user32.SetForegroundWindow(besitzer)
        if art == "ordner":
            RUECKRUF = ctypes.WINFUNCTYPE(ctypes.c_int, w.HWND, w.UINT, w.LPARAM, w.LPARAM)
            startpuffer = ctypes.create_unicode_buffer(start or "")

            def rueckruf(hwnd, msg, lp, daten):
                if msg == 1 and start:   # BFFM_INITIALIZED → BFFM_SETSELECTIONW
                    user32.SendMessageW(hwnd, 0x467, 1, ctypes.cast(startpuffer, ctypes.c_void_p).value)
                return 0

            class BROWSEINFOW(ctypes.Structure):
                _fields_ = [("hwndOwner", w.HWND), ("pidlRoot", ctypes.c_void_p), ("pszDisplayName", w.LPWSTR), ("lpszTitle", w.LPCWSTR),
                            ("ulFlags", w.UINT), ("lpfn", RUECKRUF), ("lParam", w.LPARAM), ("iImage", ctypes.c_int)]
            name = ctypes.create_unicode_buffer(260)
            bi = BROWSEINFOW(besitzer, None, ctypes.cast(name, w.LPWSTR), titel, 0x1 | 0x10 | 0x40, RUECKRUF(rueckruf), 0, 0)
            pidl = shell32.SHBrowseForFolderW(ctypes.byref(bi))
            if not pidl:
                return ""
            puffer = ctypes.create_unicode_buffer(1024)
            ok = shell32.SHGetPathFromIDListW(pidl, puffer)
            ole32.CoTaskMemFree(pidl)
            return puffer.value if ok else ""

        class OPENFILENAMEW(ctypes.Structure):
            _fields_ = [("lStructSize", w.DWORD), ("hwndOwner", w.HWND), ("hInstance", w.HINSTANCE), ("lpstrFilter", w.LPCWSTR),
                        ("lpstrCustomFilter", w.LPWSTR), ("nMaxCustFilter", w.DWORD), ("nFilterIndex", w.DWORD), ("lpstrFile", w.LPWSTR),
                        ("nMaxFile", w.DWORD), ("lpstrFileTitle", w.LPWSTR), ("nMaxFileTitle", w.DWORD), ("lpstrInitialDir", w.LPCWSTR),
                        ("lpstrTitle", w.LPCWSTR), ("Flags", w.DWORD), ("nFileOffset", w.WORD), ("nFileExtension", w.WORD),
                        ("lpstrDefExt", w.LPCWSTR), ("lCustData", w.LPARAM), ("lpfnHook", ctypes.c_void_p), ("lpTemplateName", w.LPCWSTR),
                        ("pvReserved", ctypes.c_void_p), ("dwReserved", w.DWORD), ("FlagsEx", w.DWORD)]
        fs = f"{filter_text or 'zip'} (*.zip)\0*.zip\0*.*\0*.*\0\0"   # pairs name\0pattern, terminated by two nulls
        flt = (ctypes.c_wchar * len(fs))(*fs)
        datei = ctypes.create_unicode_buffer(32768)
        ordner = start if start and os.path.isdir(start) else os.path.dirname(start or "")
        ofn = OPENFILENAMEW()
        ofn.lStructSize = ctypes.sizeof(OPENFILENAMEW)
        ofn.hwndOwner = besitzer
        ofn.lpstrFilter = ctypes.cast(flt, w.LPCWSTR)
        ofn.nFilterIndex = 1
        ofn.lpstrFile = ctypes.cast(datei, w.LPWSTR)
        ofn.nMaxFile = 32768
        ofn.lpstrInitialDir = ordner or None
        ofn.lpstrTitle = titel
        ofn.Flags = 0x1000 | 0x800 | 0x8 | 0x4 | 0x80000   # FILEMUSTEXIST, PATHMUSTEXIST, NOCHANGEDIR, HIDEREADONLY, EXPLORER
        if comdlg32.GetOpenFileNameW(ctypes.byref(ofn)):
            return datei.value
        if fehler := comdlg32.CommDlgExtendedError():   # 0 = cancelled, otherwise the dialog failed to open
            raise OSError(f"GetOpenFileNameW: Fehler {fehler:#x}")
        return ""
    finally:
        user32.DestroyWindow(besitzer)
        ole32.CoUninitialize()


def powershell_skript(art: str, start: str, titel: str, filter_text: str) -> str:
    """PowerShell with System.Windows.Forms (fallback if ctypes fails); the owner is a topmost form."""
    q = lambda s: "'" + (s or "").replace("'", "''") + "'"   # noqa: E731
    kopf = ("Add-Type -AssemblyName System.Windows.Forms; [Console]::OutputEncoding = [Text.Encoding]::UTF8; "
            "$f = New-Object System.Windows.Forms.Form -Property @{TopMost=$true; ShowInTaskbar=$false}; ")
    if art == "ordner":
        return (kopf + f"$d = New-Object System.Windows.Forms.FolderBrowserDialog; $d.Description = {q(titel)}; "
                f"$d.SelectedPath = {q(start)}; if ($d.ShowDialog($f) -eq 'OK') {{ $d.SelectedPath }}")
    return (kopf + f"$d = New-Object System.Windows.Forms.OpenFileDialog; $d.Title = {q(titel)}; "
            f"$d.Filter = {q((filter_text or 'zip') + ' (*.zip)|*.zip|*.*|*.*')}; $d.InitialDirectory = {q(os.path.dirname(start or ''))}; "
            "if ($d.ShowDialog($f) -eq 'OK') { $d.FileName }")


def _win_powershell(art: str, start: str, titel: str, filter_text: str) -> str:
    ps = netz.powershell()
    if not os.path.isfile(ps):
        raise KeinDialog("PowerShell fehlt")
    r = subprocess.run([ps, "-NoProfile", "-STA", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command",
                        powershell_skript(art, start, titel, filter_text)],
                       capture_output=True, timeout=FRIST, stdin=subprocess.DEVNULL, creationflags=0x08000000)   # CREATE_NO_WINDOW
    if r.returncode != 0:
        raise KeinDialog(f"PowerShell rc {r.returncode}")
    return r.stdout.decode("utf-8", "replace").strip()


def _windows(art: str, start: str, titel: str, filter_text: str) -> str:
    try:
        return _win_ctypes(art, start, titel, filter_text)
    except (OSError, AttributeError, ValueError, ImportError):
        return _win_powershell(art, start, titel, filter_text)


def waehlen(art: str, start: str = "", titel: str = "", filter_text: str = "") -> str:
    """Open a file dialog (art "ordner" or "zip"). Returns the chosen path, "" on cancel. KeinDialog: use the text field.
    Only one dialog at a time; a second request raises ValueError instead of KeinDialog."""
    if art not in ARTEN:
        raise ValueError(f"Art {art!r}")
    if not _SPERRE.acquire(blocking=False):
        raise ValueError("Ein Auswahlfenster ist schon offen.")
    try:
        if start and not os.path.exists(start):
            start = os.path.dirname(start) if os.path.isdir(os.path.dirname(start)) else ""
        return (_windows if os.name == "nt" else _linux)(art, start, titel, filter_text)
    finally:
        _SPERRE.release()
