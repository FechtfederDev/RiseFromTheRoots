"""Shared base of both setup paths (release/setup.py with the core, release/setup_sdxl.py for the SDXL set, which is not
part of version 0.1): console output and questions, system check (CPU, RAM, disk, GPUs and VRAM on Linux and Windows),
backend choice and assessment, PyTorch pins and the measurement file messungen/messung-<name>-<date>.json.
Standard library only."""
import getpass
import json
import os
import platform
import re
import shutil
import socket
import sys
from datetime import datetime
from pathlib import Path

R = Path(__file__).resolve().parents[1]
if str(R) not in sys.path:   # kern_rfr/ sits next to this folder, both in the release and in the repository
    sys.path.insert(0, str(R))
from kern_rfr import amd, texte  # noqa: E402  (standard library only)

ARBEIT = R / "arbeit"
MESSUNGEN = R / "messungen"
TORCH_VERSION = "2.11.0"     # PyTorch version of the setup environment
TORCH = {"rocm": ("https://download.pytorch.org/whl/rocm7.2", f"torch=={TORCH_VERSION}+rocm7.2"),
         "cuda": ("https://download.pytorch.org/whl/cu128", f"torch=={TORCH_VERSION}+cu128"),
         "cpu": ("https://download.pytorch.org/whl/cpu", f"torch=={TORCH_VERSION}+cpu")}
# AMD on Windows: the PyTorch index has ROCm for Linux only, AMD's own index has Windows packages. This version is the one the
# ComfyUI installation guide names for Windows; the packages of the card are chosen by an extra (kern_rfr/amd.py).
TORCH_ROCM_WINDOWS = {"index": "https://stable.repo.amd.com/rocm/whl-next/", "torch": "2.13.0+rocm10.0.0", "torchvision": "0.28.0+rocm10.0.0"}
# ram_gb: the generator uses 8.1 to 8.9 GB RSS, of which only 0 to 2.9 GB can be paged out, plus 2 to 3 GB for system
# and desktop; 8 GB RAM is not enough, 10 GB with swap is tight
PYTHON_MAX = (3, 14)      # torch 2.11.0 has no wheels for newer versions (cp310 to cp314)
# vram_gb 8: with torch 2.11+rocm7.2 the `cngruppe` memory mode peaks at 7.0 GiB
MIN = {"python": (3, 10), "ram_gb": 10, "frei_gb": 45, "vram_gb": 8}
VRAM_TOLERANZ = 0.5   # GB: cards report slightly less than their nominal size (12 GB → 11.9 GiB, mem_info_vram_total, firmware share)
PLATZ_GB = {"rocm": 45, "cuda": 40, "cpu": 20}   # environment (ROCm torch about 20 GB unpacked) + models 9 GB + data
# AMD on Windows: PyTorch 4.3 GB unpacked for one card, 11.1 GB for all cards, plus the download (1.5 or 5.5 GB) while installing
PLATZ_ROCM_WINDOWS_GB = {"karte": 30, amd.ALLE: 40}


def log(text: str):
    print(f"[setup] {text}", flush=True)


def fragen(frage: str, ohne: str) -> str:
    """Asks on the console. Without input (no terminal, e.g. a service) aborts with a clear message instead of EOFError;
        `ohne` names the option that gives the answer."""
    try:
        return input(frage)
    except EOFError:
        raise SystemExit(texte.m("log.ohne_eingabe", ohne=ohne)) from None


# --- 2. System ------------------------------------------------------------------------------------------------------

def _lesen(p: Path) -> str:
    try:
        return p.read_text(errors="replace", encoding="utf-8")
    except OSError:
        return ""


VENDOR_PCI = {"0x1002": "AMD", "0x10de": "NVIDIA", "0x8086": "Intel", "1002": "AMD", "10DE": "NVIDIA", "8086": "Intel"}


def gpus_aus_windows_registry(eintraege: list[dict]) -> list[dict]:
    """Display adapters from the values of class {4d36e968-…} under HKLM\\SYSTEM\\CurrentControlSet\\Control\\Class (pure function,
        so it can be tested on Linux): per entry `DriverDesc`, `MatchingDeviceId` (PCI\\VEN_1002&DEV_…) and
        `HardwareInformation.qwMemorySize` (bytes, 64 bit; `AdapterRAM` from WMI is capped at 4 GB and unusable). Software
        adapters (Microsoft Basic Display) do not count. AMD cards get `rocm` (extra for AMD's PyTorch packages, "" if the card
        is not supported) and `integriert`."""
    gpus = []
    for e in eintraege:
        m = re.search(r"VEN_([0-9A-F]{4})(?:&DEV_([0-9A-F]{4}))?", str(e.get("MatchingDeviceId", "")), re.I)
        name = str(e.get("DriverDesc", "")).strip()
        if not m or not name or "Basic" in name:
            continue
        vram = e.get("HardwareInformation.qwMemorySize")
        if isinstance(vram, (bytes, bytearray)):
            vram = int.from_bytes(vram, "little")
        g = {"pfad": str(e.get("MatchingDeviceId", "")), "hersteller": VENDOR_PCI.get(m.group(1).upper(), m.group(1)),
             "name": name, "vram_gb": round(vram / 2**30, 1) if isinstance(vram, int) and vram > 0 else None}
        if g["hersteller"] == "AMD":
            g["rocm"], g["integriert"] = amd.einordnen(m.group(2) or "", name)
            g["treiber"] = str(e.get("DriverVersion", ""))
        gpus.append(g)
    return gpus


def _windows_hardware() -> dict:
    """CPU name, AVX2, RAM and display adapters on Windows (standard library only: winreg, ctypes). Missing values: None."""
    import ctypes
    import winreg
    aus: dict = {"cpu": None, "avx2": None, "ram_gb": None, "gpus": []}
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
            aus["cpu"] = str(winreg.QueryValueEx(k, "ProcessorNameString")[0]).strip()
    except OSError:
        pass
    try:
        aus["avx2"] = bool(ctypes.windll.kernel32.IsProcessorFeaturePresent(40))   # PF_AVX2_INSTRUCTIONS_AVAILABLE (Windows 10 2004+)
    except (OSError, AttributeError):
        pass

    class MemStatus(ctypes.Structure):
        _fields_ = [("laenge", ctypes.c_ulong), ("last", ctypes.c_ulong), ("gesamt", ctypes.c_ulonglong), ("frei", ctypes.c_ulonglong),
                    ("seite_g", ctypes.c_ulonglong), ("seite_f", ctypes.c_ulonglong), ("virt_g", ctypes.c_ulonglong),
                    ("virt_f", ctypes.c_ulonglong), ("erw", ctypes.c_ulonglong)]
    try:
        ms = MemStatus()
        ms.laenge = ctypes.sizeof(MemStatus)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms)):
            aus["ram_gb"] = round(ms.gesamt / 2**30, 1)
    except (OSError, AttributeError):
        pass
    eintraege = []
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}") as klasse:
            for i in range(32):
                try:
                    with winreg.OpenKey(klasse, f"{i:04d}") as k:
                        e = {}
                        for n in ("DriverDesc", "DriverVersion", "MatchingDeviceId", "HardwareInformation.qwMemorySize"):
                            try:
                                e[n] = winreg.QueryValueEx(k, n)[0]
                            except OSError:
                                pass
                        eintraege.append(e)
                except OSError:
                    continue
    except OSError:
        pass
    aus["gpus"] = gpus_aus_windows_registry(eintraege)
    return aus


def nvidia_ergaenzen(gpus: list[dict], karten: list[dict]) -> list[dict]:
    """Merges the cards reported by nvidia-smi (kern_rfr/nvidia.py) into the list from sysfs, where the NVIDIA driver reports
        neither name nor VRAM. Matched by PCI address; a card missing in sysfs (driver without modeset) is added."""
    gpus = [dict(g) for g in gpus]
    for k in karten:
        g = next((g for g in gpus if k.get("pci") and g["pfad"].lower().endswith(k["pci"])), None)
        if g is None:
            g = {"pfad": k.get("pci") or "nvidia-smi", "hersteller": "NVIDIA"}
            gpus.append(g)
        g.update(name=k["name"], vram_gb=k["vram_gb"], treiber=k["treiber"])
    return gpus


def system_erfassen(sysfs: Path = Path("/sys/class/drm"), proc: Path = Path("/proc"), platz: Path = R, windows: dict | None = None,
                    nvidia_karten: list[dict] | None = None) -> dict:
    """Hardware and operating system. Linux from /proc and /sys, NVIDIA cards from nvidia-smi (`nvidia_karten`), Windows
        from the registry (`windows`). Both sources can be injected for tests."""
    if windows is None and os.name == "nt":
        windows = _windows_hardware()
    cpuinfo = _lesen(proc / "cpuinfo")
    flags = set(re.search(r"^flags\s*:\s*(.*)$", cpuinfo, re.M).group(1).split()) if "flags" in cpuinfo else set()
    modell = re.search(r"^model name\s*:\s*(.*)$", cpuinfo, re.M)
    mem = re.search(r"^MemTotal:\s*(\d+)", _lesen(proc / "meminfo"), re.M)
    gpus = []
    for dev in sorted(sysfs.glob("card[0-9]*/device")):
        vendor = _lesen(dev / "vendor").strip()
        if not vendor or any(g["pfad"] == str(dev.resolve()) for g in gpus):
            continue
        vram = _lesen(dev / "mem_info_vram_total").strip()
        name = _lesen(dev / "product_name").strip() or _lesen(dev / "device").strip()
        gpus.append({"pfad": str(dev.resolve()), "hersteller": VENDOR_PCI.get(vendor, vendor),
                     "name": name, "vram_gb": round(int(vram) / 2**30, 1) if vram.isdigit() else None})
    if windows is None:
        if str(R) not in sys.path:   # kern_rfr/ sits next to this folder, both in the release and in the repository
            sys.path.insert(0, str(R))
        from kern_rfr import nvidia
        nvidia_karten = nvidia.abfragen() if nvidia_karten is None else nvidia_karten
        gpus = nvidia_ergaenzen(gpus, nvidia_karten)
    try:
        frei = shutil.disk_usage(platz).free / 2**30   # platform independent (os.statvfs does not exist on Windows)
    except OSError:
        frei = None
    w = windows or {}
    cpu = modell.group(1).strip() if modell else (w.get("cpu") or platform.processor())
    ram = round(int(mem.group(1)) / 2**20, 1) if mem else w.get("ram_gb")
    return {"os": f"{platform.system()} {platform.release()}", "distribution": _os_release(),
            "python": platform.python_version(), "cpu": cpu,
            "kerne": os.cpu_count(), "avx2": "avx2" in flags if flags else w.get("avx2"),
            "ram_gb": ram, "frei_gb": round(frei, 1) if frei is not None else None, "gpus": gpus or w.get("gpus", []),
            "kfd": Path("/dev/kfd").exists(), "nvidia": bool(nvidia_karten) or shutil.which("nvidia-smi") is not None,
            **({"nvidia_karten": nvidia_karten} if nvidia_karten is not None else {})}


def _os_release() -> str:
    t = _lesen(Path("/etc/os-release"))
    m = re.search(r'^PRETTY_NAME="?([^"\n]*)', t, re.M)
    return m.group(1) if m else ""


def windows_karten(s: dict, wunsch: str = "auto") -> list[dict]:
    """Windows: the cards the conversion can use (NVIDIA with driver, AMD with released packages). Integrated graphics count
        with `auto` only if they have enough memory of their own, and never next to a separate card that is large enough."""
    reicht = lambda g: (g["vram_gb"] or 0) >= MIN["vram_gb"] - VRAM_TOLERANZ  # noqa: E731
    karten = [g for g in s["gpus"] if (g["hersteller"] == "NVIDIA" and s["nvidia"] and wunsch != "rocm")
              or (g["hersteller"] == "AMD" and g.get("rocm") and wunsch != "cuda")]
    if wunsch not in ("rocm", "cuda"):
        karten = [g for g in karten if not g.get("integriert") or reicht(g)]
    return [g for g in karten if not g.get("integriert") and (g["vram_gb"] is None or reicht(g))] or karten


def windows_rocm(s: dict) -> str:
    """Extra for AMD's PyTorch packages of the card that computes, "" without such a card (always on Linux)."""
    return max((g for g in windows_karten(s, "rocm")), key=lambda g: g["vram_gb"] or 0, default={}).get("rocm", "")


def platz_gb(backend: str, geraet: str = "") -> int | None:
    """Free disk space needed for the conversion; `geraet` as from windows_rocm."""
    if backend == "rocm" and geraet:
        return PLATZ_ROCM_WINDOWS_GB.get(geraet, PLATZ_ROCM_WINDOWS_GB["karte"])
    return PLATZ_GB.get(backend)


def backend_waehlen(s: dict, wunsch: str = "auto", vram_min: float | None = None) -> str:
    """vram_min: smallest card usable for the GPU (default MIN for SDXL; the core setup passes the limit of its model).
        With two cards the larger one that can compute wins: an AMD iGPU next to an NVIDIA card gives cuda."""
    if wunsch != "auto":
        return wunsch
    grosse = [g for g in s["gpus"] if (g["vram_gb"] or 0) >= (vram_min or MIN["vram_gb"]) - VRAM_TOLERANZ]
    for g in sorted(grosse, key=lambda g: -g["vram_gb"]):
        if g["hersteller"] == "AMD" and (s["kfd"] or g.get("rocm")):
            return "rocm"
        if g["hersteller"] == "NVIDIA" and s["nvidia"]:
            return "cuda"
    if s["nvidia"]:
        return "cuda"
    return "cpu"


def bewerten(s: dict, backend: str, vram_min: float | None = None) -> tuple[list[str], list[str]]:
    """→ (problems that prevent the start; warnings). vram_min as in backend_waehlen."""
    probleme, warnungen = [], []
    vram_min = vram_min or MIN["vram_gb"]
    if tuple(int(x) for x in s["python"].split(".")[:2]) < MIN["python"]:
        probleme.append(texte.m("sys.py.alt", version=s["python"], min=".".join(map(str, MIN["python"]))))
    if tuple(int(x) for x in s["python"].split(".")[:2]) > PYTHON_MAX:
        probleme.append(texte.m("sys.py.neu", version=s["python"], torch=TORCH_VERSION, max=".".join(map(str, PYTHON_MAX))))
    # 0.5 GB margin: Windows reports only about 7.9 GB of 8 GB installed memory (hardware reserve)
    if s["ram_gb"] is not None and s["ram_gb"] < MIN["ram_gb"] - 0.5:
        probleme.append(texte.m("sys.ram", gb=s["ram_gb"], min=MIN["ram_gb"]))
    geraet = windows_rocm(s) if backend == "rocm" else ""
    if s["frei_gb"] is not None and s["frei_gb"] < platz_gb(backend, geraet):
        probleme.append(texte.m("sys.platz", gb=s["frei_gb"], min=platz_gb(backend, geraet)))
    if backend == "cpu":
        warnungen.append(texte.m("sys.cpu"))
        if s["avx2"] is False:
            warnungen.append(texte.m("sys.avx2"))
    if geraet:
        warnungen.append(texte.m("sys.rocm.windows"))
        if str(s.get("os", "")).startswith("Windows 10"):
            warnungen.append(texte.m("sys.rocm.windows10"))
    elif backend == "rocm" and not s["kfd"]:
        probleme.append(texte.m("sys.kfd"))
    if backend in ("rocm", "cuda") and not any((g["vram_gb"] or 0) >= vram_min - VRAM_TOLERANZ for g in s["gpus"]):
        warnungen.append(texte.m("sys.gpu.vram", gb=vram_min))
    if backend == "cuda":
        warnungen.append(texte.m("sys.cuda"))
    return probleme, warnungen


# --- Measurement file -----------------------------------------------------------------------------------------------

def anonym(text: str, ersetzen: dict[str, str]) -> str:
    """Replace private details: the longest paths first (also with / instead of \\ and with doubled \\ from JSON), then
        everything below a user folder, then user and host name as whole words (three characters or more)."""
    for alt, neu in sorted(ersetzen.items(), key=lambda x: -len(x[0])):
        if len(alt) < 3:
            continue
        if re.search(r"[\\/]", alt):
            for form in {alt.replace("\\", "\\\\"), alt, alt.replace("\\", "/")}:
                text = re.sub(re.escape(form), lambda _: neu, text, flags=re.I)
        else:
            text = re.sub(rf"(?<!\w){re.escape(alt)}(?!\w)", lambda _: neu, text, flags=re.I)
    return re.sub(r"(?i)((?:[a-z]:)?(?:\\\\|\\|/)(?:users|home)(?:\\\\|\\|/))[^\\/\r\n\"']+", r"\1<user>", text)


def private_angaben(s2: str, w: Path) -> dict[str, str]:
    d = {str(R): "<release>", str(w): "<library>", str(Path.home()): "<home>", s2: "<s2>", socket.gethostname(): "<computer>"}
    try:
        d[getpass.getuser()] = "<user>"
    except (OSError, KeyError, ImportError):
        pass
    return {k: v for k, v in d.items() if k}


def ohne_namen(wert, ersetzen: dict[str, str]):
    """Copy of a measurement value without private details: texts through `anonym`, a value that is a folder outside the
    release becomes `<path>` (device paths below /sys stay)."""
    if isinstance(wert, dict):
        return {k: ohne_namen(v, ersetzen) for k, v in wert.items()}
    if isinstance(wert, list):
        return [ohne_namen(v, ersetzen) for v in wert]
    if not isinstance(wert, str):
        return wert
    text = anonym(wert, ersetzen)
    return "<path>" if re.match(r"(?:/(?!sys/)|[A-Za-z]:[\\/]|\\\\)\S", text) and "\n" not in text else text


class Messung:
    """messungen/messung-<name>-<date>.json. An incomplete run is continued on the next start (same file, new entry in
        `laeufe`); after a complete run a new file begins. The file may be attached to a
        public report, so it is written without computer name, user name and folders (`ohne_namen`)."""

    def __init__(self, rechner: str, ziel: dict):
        self.privat = private_angaben("", Path())
        MESSUNGEN.mkdir(parents=True, exist_ok=True)
        zustand = ARBEIT / "messung-aktuell.txt"
        alt = R / zustand.read_text(encoding="utf-8").strip() if zustand.exists() else None
        self.daten = json.loads(alt.read_text(encoding="utf-8")) if alt and alt.exists() else None
        if self.daten and (self.daten.get("fertig") or self.daten.get("ziel") != ziel):
            self.daten = None
        if self.daten is None:
            datum = datetime.now().strftime("%Y%m%d-%H%M")
            self.pfad = MESSUNGEN / f"messung-{_dateiname(rechner)}-{datum}.json"
            nr = 1
            while self.pfad.exists():   # finished run within the same minute: do not overwrite
                nr += 1
                self.pfad = MESSUNGEN / f"messung-{_dateiname(rechner)}-{datum}-{nr}.json"
            self.daten = {"version": 1, "rechner": rechner, "ziel": ziel, "laeufe": [], "schritte": {},
                          "fertig": False}
        else:
            self.pfad = alt
        ARBEIT.mkdir(parents=True, exist_ok=True)
        zustand.write_text(str(self.pfad.relative_to(R)), encoding="utf-8")
        self.lauf = {"nr": len(self.daten["laeufe"]) + 1, "start": _jetzt(), "status": "laeuft"}
        self.daten["laeufe"].append(self.lauf)
        self.daten["fortgesetzt"] = len(self.daten["laeufe"]) > 1
        self.schreiben()

    def schreiben(self):
        tmp = self.pfad.with_suffix(".neu")
        tmp.write_text(json.dumps(ohne_namen(self.daten, self.privat), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp, self.pfad)


def _dateiname(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9-]+", "-", s).strip("-").lower() or "rechner"


def _jetzt() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")
