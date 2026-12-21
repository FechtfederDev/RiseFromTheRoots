"""ComfyUI backend: FLUX.2 klein 4B as an edit model via the ComfyUI HTTP API.

The input image is sent via /upload/image and the result fetched via /view, without copying files into ComfyUI/input.
ComfyUI runs as a subprocess (`starten`, no shell, platform-neutral) or is already running (`ComfyUI(url=…)`).
Standard library only.

Setup, setup UI and asset converter all start the service from the setup's environment the same way
(`dienst_starten`, parameters from the state file written by `dienst_merken`/read by `dienst_lesen` in the library)."""
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

from kern_rfr import amd, nvidia, texte

STANDARD_URL = "http://127.0.0.1:8188"
MEGAPIXEL = 1.0   # input size (total pixels) for the 8 GB model
UNET = "flux-2-klein-4b-Q8_0.gguf"
CLIP = "Qwen3-4B-Q8_0.gguf"
VAE = "flux2-vae.safetensors"


def graph_flux2klein(bild: str, prompt: str, seed: int, praefix: str, megapixel: float = MEGAPIXEL) -> dict:
    """FLUX.2 klein 4B (distilled, 4 steps, cfg 1) as edit: input as reference latent. GGUF Q8_0, text encoder Qwen3-4B Q8_0."""
    return {
        "1": {"class_type": "LoadImage", "inputs": {"image": bild}},
        "2": {"class_type": "ImageScaleToTotalPixels", "inputs": {
            "image": ["1", 0], "upscale_method": "lanczos", "megapixels": megapixel, "resolution_steps": 16}},
        "3": {"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": UNET}},
        "4": {"class_type": "CLIPLoaderGGUF", "inputs": {"clip_name": CLIP, "type": "flux2"}},
        "5": {"class_type": "VAELoader", "inputs": {"vae_name": VAE}},
        "6": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["4", 0], "text": prompt}},
        "7": {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["6", 0]}},
        "8": {"class_type": "VAEEncode", "inputs": {"pixels": ["2", 0], "vae": ["5", 0]}},
        "9": {"class_type": "ReferenceLatent", "inputs": {"conditioning": ["6", 0], "latent": ["8", 0]}},
        "10": {"class_type": "ReferenceLatent", "inputs": {"conditioning": ["7", 0], "latent": ["8", 0]}},
        "11": {"class_type": "GetImageSize", "inputs": {"image": ["2", 0]}},
        "12": {"class_type": "EmptyFlux2LatentImage", "inputs": {"width": ["11", 0], "height": ["11", 1], "batch_size": 1}},
        "13": {"class_type": "Flux2Scheduler", "inputs": {"steps": 4, "width": ["11", 0], "height": ["11", 1]}},
        "14": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "euler"}},
        "15": {"class_type": "RandomNoise", "inputs": {"noise_seed": seed}},
        "16": {"class_type": "CFGGuider", "inputs": {"model": ["3", 0], "positive": ["9", 0], "negative": ["10", 0], "cfg": 1.0}},
        "17": {"class_type": "SamplerCustomAdvanced", "inputs": {
            "noise": ["15", 0], "guider": ["16", 0], "sampler": ["14", 0], "sigmas": ["13", 0], "latent_image": ["12", 0]}},
        "18": {"class_type": "VAEDecodeTiled", "inputs": {"samples": ["17", 0], "vae": ["5", 0], "tile_size": 512,
                                                         "overlap": 64, "temporal_size": 64, "temporal_overlap": 8}},
        "19": {"class_type": "SaveImage", "inputs": {"images": ["18", 0], "filename_prefix": praefix}},
    }


VERGROESSERUNG = 4   # input: original ×4 Lanczos (RGBA)


def auf_grund(bild, grund=(255, 0, 255)):
    """Composite the input onto the key background (FLUX has no alpha)."""
    from PIL import Image
    g = Image.new("RGBA", bild.size, (*grund, 255))
    g.alpha_composite(bild.convert("RGBA"))
    return g.convert("RGB")


def eingangsbild(original, grund=(255, 0, 255), ebene=None):
    """The image sent to ComfyUI: original ×4 Lanczos on magenta (`orig_<n>.png`).
    `ebene` (RGBA, same size) is composited over the upscaled original."""
    from PIL import Image
    o = original.convert("RGBA")
    g = o.resize((o.width * VERGROESSERUNG, o.height * VERGROESSERUNG), Image.LANCZOS)
    if ebene is not None:
        if ebene.size != g.size:
            raise ValueError(f"Eingangsebene {ebene.width}×{ebene.height} statt {g.width}×{g.height}")
        g.alpha_composite(ebene.convert("RGBA"))
    return auf_grund(g, grund)


MODELLDATEIEN = (("unet", "diffusion_models", UNET), ("clip", "text_encoders", CLIP), ("vae", "vae", VAE))


def modell_pfade(comfy_ordner) -> dict:
    """Paths of the three model files in a ComfyUI folder."""
    return {k: Path(comfy_ordner) / "models" / u / n for k, u, n in MODELLDATEIEN}


def _multipart(felder: dict, datei: tuple[str, str, bytes]) -> tuple[bytes, str]:
    grenze = uuid.uuid4().hex
    teile = []
    for k, v in felder.items():
        teile.append(f'--{grenze}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    feld, name, inhalt = datei
    teile.append(f'--{grenze}\r\nContent-Disposition: form-data; name="{feld}"; filename="{name}"\r\n'
                 f"Content-Type: image/png\r\n\r\n".encode() + inhalt + b"\r\n")
    teile.append(f"--{grenze}--\r\n".encode())
    return b"".join(teile), f"multipart/form-data; boundary={grenze}"


class ComfyUI:
    """Client for a running ComfyUI service."""

    def __init__(self, url: str = STANDARD_URL, frist: float = 900, takt: float = 1.0):
        self.url, self.frist, self.takt = url.rstrip("/"), frist, takt

    def _get(self, pfad: str) -> bytes:
        with urllib.request.urlopen(self.url + pfad, timeout=30) as r:
            return r.read()

    def _post(self, pfad: str, daten: bytes, typ: str) -> bytes:
        req = urllib.request.Request(self.url + pfad, data=daten, headers={"Content-Type": typ})
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.read()

    def lebt(self) -> bool:
        try:
            self._get("/system_stats")
            return True
        except (OSError, urllib.error.URLError):
            return False

    def hochladen(self, name: str, png: bytes) -> str:
        daten, typ = _multipart({"overwrite": "true", "type": "input"}, ("image", name, png))
        return json.loads(self._post("/upload/image", daten, typ))["name"]

    def ausfuehren(self, graph: dict) -> bytes:
        """Submit a graph, wait for completion, return the first output image as PNG bytes."""
        pid = json.loads(self._post("/prompt", json.dumps({"prompt": graph}).encode(), "application/json"))["prompt_id"]
        t0 = time.time()
        while time.time() - t0 < self.frist:
            h = json.loads(self._get(f"/history/{urllib.parse.quote(pid)}"))
            if pid in h:
                st = h[pid].get("status", {})
                if st.get("status_str") != "success":
                    raise RuntimeError(json.dumps(st.get("messages", []))[:1500])
                for ausgabe in h[pid].get("outputs", {}).values():
                    for b in ausgabe.get("images", []):
                        q = urllib.parse.urlencode({"filename": b["filename"], "subfolder": b.get("subfolder", ""),
                                                    "type": b.get("type", "output")})
                        return self._get("/view?" + q)
                raise RuntimeError(texte.m("grund.comfy.bild"))
            time.sleep(self.takt)
        raise TimeoutError(texte.m("grund.comfy.frist", s=self.frist))

    def erzeugen(self, auftrag, seed: int) -> bytes:
        """Backend interface of the core: raw image (PNG) for one seed."""
        from io import BytesIO
        from PIL import Image
        puffer = BytesIO()
        ebene = Image.open(auftrag.ebene) if auftrag.ebene else None
        eingangsbild(Image.open(auftrag.eingang), tuple(auftrag.grund), ebene).save(puffer, "PNG")
        name = self.hochladen(f"rfr_{auftrag.id}.png", puffer.getvalue())
        return self.ausfuehren(graph_flux2klein(name, auftrag.prompt, seed, f"rfr/{auftrag.id}_s{seed}"))


def starten(comfy_ordner: Path, port: int = 8188, log: Path | None = None, extra: tuple = ("--reserve-vram", "7", "--cache-none"),
            python: str = ""):
    """Start ComfyUI as a subprocess (no shell). Returns the Popen; stop with beenden(). Platform-neutral: new session
    (Linux) or process group (Windows) via Popen parameters only, no Unix process group calls."""
    kw = {"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)} if sys.platform.startswith("win") \
        else {"start_new_session": True}
    ausgabe = open(log, "ab") if log else subprocess.DEVNULL
    return subprocess.Popen([python or sys.executable, "main.py", "--port", str(port), *extra], cwd=str(comfy_ordner),
                            stdout=ausgabe, stderr=subprocess.STDOUT, **kw)


def beenden(p: subprocess.Popen, frist: float = 15):
    p.terminate()
    try:
        p.wait(frist)
    except subprocess.TimeoutExpired:
        p.kill()


# ---- Service from the setup environment (setup, setup UI and asset converter share one code path)
DIENST_PORT = 8197                    # own ComfyUI of setup and converter (8188 stays free for the player's own instance)
DIENST_DATEI = "comfyui-dienst.json"  # state file in the library: how the setup started ComfyUI
FRIST_GPU, FRIST_CPU = 900, 6 * 3600   # seconds per image; on the CPU one takes 15 minutes to hours


def reserve_vram(vram_gb: float | None) -> int:
    """GB that ComfyUI leaves free for the desktop and other programs (`--reserve-vram`). FLUX.2 klein was measured on a
    16 GB card with 7 (ComfyUI may use 9 GB, no errors, peak 6.8 GB); every card gets the same 9 GB: 12 GB → 3,
    10 GB → 2 (at least 2 for the desktop), above 16 GB at most 7. Without a value 7. An 8 GB card thus leaves ComfyUI
    at most 6 GB; FLUX Q8 was verified bit-identical under a hard torch limit of 6.0 GiB (process 5.8 GiB) and 4.5 GiB."""
    return 7 if not vram_gb else max(2, min(7, round(vram_gb - 9)))


def dienst_extra(backend: str = "", vram_gb: float | None = None, nummer: int | None = None) -> tuple:
    """With `cpu`: `--cpu`, since ComfyUI does not fall back to the CPU by itself without a GPU (PyTorch CPU build).
    Otherwise `--reserve-vram` according to the card size (reserve_vram), with `nummer` also the device number.
    `--cache-none`: by default ComfyUI keeps the results of earlier images in main memory. Every graphic has its own
    input and text, so nothing is reused; measured growth about 1 GB per building until the memory was full, without the
    cache at most 6.7 GB over 19 buildings and 3 loading screens, with pixel-identical images."""
    if backend == "cpu":
        return ("--cpu", "--cache-none")
    return ("--reserve-vram", str(reserve_vram(vram_gb)), "--cache-none", *(("--cuda-device", str(nummer)) if nummer is not None else ()))


def dienst_starten(ordner: Path, py: str, log_datei: Path, frist: float = 300, backend: str = "", vram_gb: float | None = None,
                   port: int = DIENST_PORT, log=print, gestartet=None):
    """Start ComfyUI from `ordner` with Python `py` and wait until it responds. With `cuda`, and with `rocm` on
    Windows, first verify that the GPU can compute (old driver, unsupported GPU). `gestartet(Popen)` receives the process right after start (so a caller
    that exits earlier can stop it).
    Returns (Popen, ComfyUI). Errors raise SystemExit with a message; the process is stopped as well (also on Ctrl+C
    and SIGTERM: ComfyUI runs in its own session and would otherwise keep holding VRAM)."""
    if backend == "cuda":
        test = nvidia.rechentest(py)
        if not test["ok"]:
            raise SystemExit(texte.m("log.nvidia.rechnet_nicht", fehler=test.get("fehler")))
        log(texte.m("log.nvidia.ok", geraet=test["geraet"], torch=test["torch"], cuda=test["cuda"]))
    nummer = None
    if backend == "rocm" and os.name == "nt":
        test = amd.rechentest(py)
        if not test["ok"]:
            raise SystemExit(texte.m("log.amd.rechnet_nicht", fehler=test.get("fehler")))
        nummer = test["nummer"]
        log(texte.m("log.amd.ok", geraet=test["geraet"], torch=test["torch"], hip=test["hip"]))
    p = starten(ordner, port, log_datei, extra=dienst_extra(backend, vram_gb, nummer), python=py)
    if gestartet:
        gestartet(p)
    be = ComfyUI(f"http://127.0.0.1:{port}", frist=FRIST_CPU if backend == "cpu" else FRIST_GPU)
    t0 = time.monotonic()
    try:
        while not be.lebt():
            if p.poll() is not None:
                raise SystemExit(texte.m("log.comfy.ende", rc=p.returncode, datei=log_datei))
            if time.monotonic() - t0 > frist:
                raise SystemExit(texte.m("log.comfy.stumm", s=frist, datei=log_datei))
            time.sleep(1)
    except BaseException:
        beenden(p)
        raise
    return p, be


def _relativ(p: Path, w: Path) -> str:
    """Without resolving links: `comfyui-venv/bin/python` links to the system Python, the environment depends on the link path."""
    a = Path(os.path.abspath(p))
    try:
        return a.relative_to(os.path.abspath(w)).as_posix()
    except ValueError:
        return str(a)


def dienst_merken(wurzel: Path, ordner: Path, py: str, backend: str = "", vram_gb: float | None = None) -> Path:
    """Record for the converter how the setup started ComfyUI: `<bibliothek>/comfyui-dienst.json`. Paths inside the
    library are relative (library may move), outside absolute (`--comfy-ordner`)."""
    f = Path(wurzel) / DIENST_DATEI
    f.write_text(json.dumps({"ordner": _relativ(ordner, wurzel), "python": _relativ(Path(py or sys.executable), wurzel),
                             "backend": backend, "vram_gb": vram_gb}, indent=1), encoding="utf-8")
    return f


def dienst_lesen(wurzel: Path) -> dict | None:
    """Startable environment in the library: the setup's state file, else (older library without it) `comfyui/` with
    `comfyui-venv`, backend from the stamp file. Returns {ordner, python, backend, vram_gb} or None if ComfyUI or
    Python is missing (never set up or removed by the setup, `--aufraeumen`)."""
    w = Path(wurzel)
    try:
        d = json.loads((w / DIENST_DATEI).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        venv = w / "comfyui-venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        try:
            torch = " ".join(json.loads((w / "comfyui-stempel.json").read_text(encoding="utf-8")).get("torch", []))
        except (OSError, ValueError, AttributeError):
            torch = ""
        d = {"ordner": "comfyui", "python": str(venv), "backend": "cpu" if "+cpu" in torch else "", "vram_gb": None}
    ordner, py = w / d.get("ordner", ""), w / d.get("python", "")   # absolute paths stay absolute
    if not (ordner / "main.py").is_file() or not py.is_file():
        return None
    return {"ordner": ordner, "python": str(py), "backend": d.get("backend") or "", "vram_gb": d.get("vram_gb")}
