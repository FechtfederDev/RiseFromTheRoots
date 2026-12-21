"""AMD GPU classification for the conversion on Windows and a compute check, standard library only.

On Linux PyTorch comes from download.pytorch.org (ROCm 7.2). On Windows it comes from AMD's package index, where the GPU
kernels are separate packages, selected with an extra such as `torch[device-gfx1201]`. The extra follows from the PCI
device id; AMD's "GFX target lookup table" (ROCm/TheRock, RELEASES.md) maps chips to targets, SUPPORTED_GPUS.md lists the
targets released for Windows (gfx1010 to gfx1201)."""
import json
import re
import subprocess

ALLE = "device-all"   # kernels for every supported card: larger download, used for cards missing in the table
# PCI device ids per target (names of the chips from pci.ids)
ZIELE = {
    "gfx1201": ("7550", "7551"),                                                          # Navi 48: RX 9070, AI PRO R9700
    "gfx1200": ("7590",),                                                                 # Navi 44: RX 9060
    "gfx1100": ("7448", "7449", "744A", "744B", "744C", "745E"),                          # Navi 31: RX 7900
    "gfx1101": ("7460", "7461", "7470", "747E"),                                          # Navi 32: RX 7700 XT, 7800 XT
    "gfx1102": ("73F0", "7480", "7481", "7483", "7487", "7489", "748B", "7499", "749F"),  # Navi 33: RX 7600
    "gfx1030": ("73A1", "73A2", "73A3", "73A5", "73AB", "73AE", "73AF", "73BF"),          # Navi 21: RX 6800, 6900
    "gfx1031": ("73C3", "73CE", "73DF"),                                                  # Navi 22: RX 6700
    "gfx1032": ("73E0", "73E1", "73E3", "73EF", "73FF"),                                  # Navi 23: RX 6600
    "gfx1034": ("7421", "7422", "7423", "7424", "743F"),                                  # Navi 24: RX 6400, 6500 XT
    "gfx1010": ("7310", "7312", "7319", "731B", "731E", "731F"),                          # Navi 10: RX 5600, 5700
    "gfx1011": ("7360", "7362"),                                                          # Navi 12
    "gfx1012": ("7340", "7341", "7347", "734F"),                                          # Navi 14: RX 5500
}
ZIELE_INTEGRIERT = {   # graphics inside the processor
    "gfx1033": ("1435", "163F"),                          # Van Gogh
    "gfx1035": ("164D", "1681"),                          # Rembrandt: Radeon 680M
    "gfx1036": ("13C0", "1506", "164E"),                  # Raphael, Granite Ridge, Mendocino
    "gfx1103": ("15BF", "15C8", "164F", "1900", "1901"),  # Phoenix, Hawk Point: Radeon 780M
    "gfx1150": ("150E",),                                 # Strix: Radeon 890M
    "gfx1151": ("1586",),                                 # Strix Halo
    "gfx1152": ("1114",),                                 # Krackan
    "gfx1153": ("1902",),                                 # Krackan 2: Radeon 820M
}
# Chips older than RDNA (GCN, Polaris, Vega): no released kernels for Windows
_ALT_INTEGRIERT = {"15D8", "15DD", "15E7", "1636", "1638", "164C"}   # Raven, Picasso, Renoir, Lucienne, Cezanne, Barcelo
_ALT_NAME = re.compile(r"\bRX\s?[45]\d\d\b|\bVega\b|\bRadeon VII\b|\bR[579]\b|\bHD\s?\d{4}\b|\bPro (?:WX|Duo)\b", re.I)


def einordnen(geraete_id: str, name: str = "") -> tuple[str, bool]:
    """PCI device id (four hex digits) and name of an AMD card → (extra for AMD's PyTorch packages, integrated graphics).
    The extra is "" for cards without released Windows kernels and `ALLE` for cards newer than the table."""
    i = geraete_id.upper()
    for tabelle, integriert in ((ZIELE, False), (ZIELE_INTEGRIERT, True)):
        for ziel, ids in tabelle.items():
            if i in ids:
                return f"device-{ziel}", integriert
    if i in _ALT_INTEGRIERT:
        return "", True
    try:
        n = int(i, 16)
    except ValueError:
        return "", False
    if 0x1304 <= n <= 0x131D or 0x9000 <= n <= 0x9FFF:   # integrated graphics before Zen
        return "", True
    if 0x3000 <= n <= 0x7300 or _ALT_NAME.search(name):
        return "", False
    return ALLE, False


# Cards in order of preference (separate before integrated, then by memory); the first one that computes is used. The
# convolution goes through the same libraries as the image decoder.
_TEST = """import json, torch
d = {"torch": torch.__version__, "hip": torch.version.hip, "ok": False, "geraet": "", "nummer": None}
try:
    p = [torch.cuda.get_device_properties(i) for i in range(torch.cuda.device_count())]
    if not p:
        d["fehler"] = "PyTorch finds no AMD card"
    for i in sorted(range(len(p)), key=lambda i: (bool(getattr(p[i], "is_integrated", 0)), -p[i].total_memory)):
        try:
            a = torch.randn(1, 4, 64, 64, device=f"cuda:{i}")
            b = torch.nn.functional.conv2d(a, torch.randn(4, 4, 3, 3, device=f"cuda:{i}"))
            float((b[0] @ b[0].transpose(1, 2)).sum())
            d.update(ok=True, nummer=i, geraet=f"{p[i].name} ({getattr(p[i], 'gcnArchName', '?')})")
            break
        except Exception as e:
            d.setdefault("fehler", f"{p[i].name}: {type(e).__name__}: {e}"[:400])
except Exception as e:
    d["fehler"] = f"{type(e).__name__}: {e}"[:400]
print(json.dumps(d))
"""


def rechentest(py: str, ausfuehren=subprocess.run) -> dict:
    """Small computation on the card with the PyTorch of environment `py`. Returns {ok, torch, hip, geraet, nummer, fehler?};
    `nummer` is the device number for ComfyUI (`--cuda-device`), so integrated graphics are not picked by accident."""
    r = ausfuehren([py, "-c", _TEST], capture_output=True, text=True, encoding="utf-8", errors="replace")
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {"ok": False, "fehler": (r.stderr or "").strip()[-400:] or f"exit code {r.returncode}"}
