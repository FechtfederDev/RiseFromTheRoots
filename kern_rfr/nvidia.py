"""NVIDIA GPU and driver detection via nvidia-smi (ships with the driver on Windows and Linux), standard library only.

PyTorch with CUDA 12.8 needs a CUDA 12 capable driver and a GPU of at least RECHENFAEHIGKEIT_MIN compute capability.
The setup checks both before downloading several GB; `rechentest` then verifies the finished environment."""
import json
import re
import subprocess

# NVIDIA "CUDA Toolkit Release Notes", table "Minimum Required Driver Version for CUDA Minor Version Compatibility" (12.x)
TREIBER_MIN = {"nt": (528, 33), "posix": (525, 60)}
TREIBER_EMPFOHLEN = {"nt": (570, 65), "posix": (570, 26)}   # driver version matching CUDA 12.8
# Minimum compute capability. On Windows `torch._C._cuda_getArchFlags()` of 2.11.0+cu128 starts at sm_75 (GTX 16/RTX 20).
# The Linux build is not verified, so only definitely unsupported GPUs are rejected there; `rechentest` is the final check.
RECHENFAEHIGKEIT_MIN = {"nt": 7.5, "posix": 7.0}
_FELDER = ("name", "driver_version", "memory.total", "pci.bus_id", "compute_cap")


def _smi(felder) -> str:
    r = subprocess.run(["nvidia-smi", f"--query-gpu={','.join(felder)}", "--format=csv,noheader,nounits"], capture_output=True,
                       text=True, timeout=30, encoding="utf-8", errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return r.stdout if r.returncode == 0 else ""


def _zahl(s: str) -> float | None:
    m = re.search(r"\d+(\.\d+)?", s)
    return float(m.group()) if m else None


def pci_normal(s: str) -> str:
    """nvidia-smi reports the address as 00000000:01:00.0 (eight-digit upper-case domain), sysfs as 0000:01:00.0."""
    domaene, _, rest = s.strip().lower().partition(":")
    return f"{domaene[-4:]}:{rest}" if rest else ""


def parsen(csv: str) -> list[dict]:
    """nvidia-smi rows (field order `_FELDER`) → [{name, treiber, vram_gb, pci, rechenfaehigkeit}]; vram_gb in GiB,
    missing fields are None."""
    aus = []
    for z in csv.splitlines():
        t = [x.strip() for x in z.split(",")]
        if len(t) < 4 or not t[0]:
            continue
        mib = _zahl(t[2])
        aus.append({"name": t[0], "treiber": t[1], "vram_gb": round(mib / 1024, 1) if mib else None,
                    "pci": pci_normal(t[3]), "rechenfaehigkeit": _zahl(t[4]) if len(t) > 4 else None})
    return aus


def abfragen(smi=_smi) -> list[dict]:
    """All NVIDIA GPUs with driver; [] without nvidia-smi. Old drivers do not know `compute_cap`; it is omitted then."""
    try:
        return parsen(smi(_FELDER) or smi(_FELDER[:4]))
    except (OSError, subprocess.SubprocessError):
        return []


def belegt_mib(smi=_smi) -> int | None:
    """Used video memory (MiB) of the fullest GPU, for the peak VRAM of the short probe."""
    try:
        werte = [_zahl(z) for z in smi(("memory.used",)).splitlines()]
    except (OSError, subprocess.SubprocessError):
        return None
    return max((int(w) for w in werte if w is not None), default=None)


def treiber_zahl(treiber: str) -> tuple[int, int] | None:
    m = re.match(r"(\d+)\.(\d+)", treiber or "")
    return (int(m.group(1)), int(m.group(2))) if m else None


def bewerten(karten: list[dict], plattform: str) -> tuple[str, dict]:
    """Whether PyTorch with CUDA 12.8 can run on the largest GPU (`plattform`: os.name). Returns (text key or "",
    values for the text). `sys.nvidia.treiber_alt` and `sys.nvidia.karte_alt` block, `sys.nvidia.treiber_empfohlen` is a hint."""
    if not karten:
        return "", {}
    k = max(karten, key=lambda x: x["vram_gb"] or 0)
    if k["rechenfaehigkeit"] is not None and k["rechenfaehigkeit"] < RECHENFAEHIGKEIT_MIN.get(plattform, RECHENFAEHIGKEIT_MIN["posix"]):
        return "sys.nvidia.karte_alt", {"name": k["name"]}
    t = treiber_zahl(k["treiber"])
    for schluessel, grenze in (("sys.nvidia.treiber_alt", TREIBER_MIN), ("sys.nvidia.treiber_empfohlen", TREIBER_EMPFOHLEN)):
        g = grenze.get(plattform, grenze["posix"])
        if t and t < g:
            return schluessel, {"name": k["name"], "treiber": k["treiber"], "noetig": f"{g[0]}.{g[1]:02d}"}
    return "", {}


_TEST = """import json, torch
d = {"torch": torch.__version__, "cuda": torch.version.cuda, "karten": torch.cuda.get_arch_list(), "ok": False, "geraet": ""}
try:
    a = torch.randn(256, 256, device="cuda")
    float((a @ a).sum())
    d.update(ok=True, geraet=torch.cuda.get_device_name(0))
except Exception as e:
    d["fehler"] = f"{type(e).__name__}: {e}"[:400]
print(json.dumps(d))
"""


def rechentest(py: str, ausfuehren=subprocess.run) -> dict:
    """Small computation on the GPU with the PyTorch of environment `py`. Returns {ok, torch, cuda, geraet, fehler?}."""
    r = ausfuehren([py, "-c", _TEST], capture_output=True, text=True, encoding="utf-8", errors="replace")
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {"ok": False, "fehler": (r.stderr or "").strip()[-400:]}
