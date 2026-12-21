"""Full Python distribution for the conversion on Windows.

The Windows release ships an embedded Python without venv and pip, but ComfyUI needs its own environment.
`bereitstellen` downloads the full Python as a ZIP from python.org (the same build the python.org install manager uses),
pinned by version and checksum, and unpacks it into the user library. No installer: no admin rights, no registry
entries, no PATH changes, and an existing Python stays untouched; deleting the folder removes it completely. Python 3.13
is used because ComfyUI and its dependencies are best tested there."""
import hashlib
import os
import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path

from . import netz, texte

# Checksum from the python.org SPDX file (python-3.13.17-amd64.zip.spdx.json, package CPython)
PYTHON = {"version": "3.13.17", "url": "https://www.python.org/ftp/python/3.13.17/python-3.13.17-amd64.zip",
          "sha256": "b26ca4b4ee51e157836049934d2b8eabd55939be296f3130254251b6df96ec2f", "mb": 30}
UNNOETIG = ("Doc/", "Lib/test/", "include/", "libs/")   # documentation, test suite and C development files are not needed
MARKE = "rfr-python.txt"   # written after the last extracted entry: an interrupted run extracts again


def eingebettet(exe: str | None = None) -> bool:
    """Whether the program runs in the embedded Python of the Windows release (`python/` with `python3xx._pth`)."""
    return any(Path(exe or sys.executable).parent.glob("python*._pth"))


def _laden(url: str, ziel: Path) -> None:
    with netz.oeffnen(urllib.request.Request(url, headers={"User-Agent": "rfr-setup"}), timeout=60) as r, ziel.open("wb") as f:
        shutil.copyfileobj(r, f, 1 << 20)


def bereitstellen(wurzel: Path, log=print, laden=_laden, python: dict | None = None) -> str:
    """Install the full Python into `<wurzel>/python-<version>/` (first run only). Returns the path of python.exe."""
    p = python or PYTHON
    ziel = wurzel / f"python-{p['version']}"
    exe, marke = ziel / "python.exe", ziel / MARKE
    if exe.is_file() and marke.is_file() and marke.read_text(encoding="utf-8").strip() == p["sha256"]:
        return str(exe)
    log(texte.m("log.python.holen", version=p["version"], mb=p["mb"], ziel=ziel))
    shutil.rmtree(ziel, ignore_errors=True)
    wurzel.mkdir(parents=True, exist_ok=True)
    zp = wurzel / f"python-{p['version']}.zip.teil"
    try:
        laden(p["url"], zp)
        ist = hashlib.sha256(zp.read_bytes()).hexdigest()
        if ist != p["sha256"]:
            raise SystemExit(texte.m("log.python.pruefsumme", version=p["version"], ist=ist[:16], soll=p["sha256"][:16], url=p["url"]))
        with zipfile.ZipFile(zp) as z:
            for i in z.infolist():
                if not i.filename.startswith(UNNOETIG):
                    z.extract(i, ziel)
    finally:
        zp.unlink(missing_ok=True)
    marke.write_text(p["sha256"] + "\n", encoding="utf-8")
    return str(exe)


def fuer_umgebung(wurzel: Path, log=print) -> str:
    """The Python used to create the ComfyUI environment: on Windows with embedded Python the full one from the
    library, otherwise the running interpreter (Linux, or explicitly `RFR_PYTHON`)."""
    return bereitstellen(wurzel, log) if os.name == "nt" and eingebettet() else sys.executable
