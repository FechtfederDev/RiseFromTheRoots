#!/usr/bin/env python3
"""Setup of Rise from the Roots with the core library kern_rfr. The core needs numpy and Pillow (system Python).

    ./setup.sh [--oberflaeche [--lan]] [--s2 PATH] [--nur N] [--modelle-von FOLDER] [--comfy-ordner DIR] [--ja] [--nur-pruefen] …

Steps (each one resumable):
  1. Detect the Settlers II installation (kern_rfr.s2erkennung.einrichten: hash list, sprites from the archives with the
     built-in LST reader). In the release folder DATA and GFX go into the game right away (kern_rfr/spiel.py). Rise from
     the Roots is playable only once a graphics set is installed (step 9 or --set-uebernehmen, `spiel.grafikset`); only
     then does the setup name the start file and create the start menu entry and desktop icon. Without graphics only
     Return to the Roots starts, with an error message. --nur-spiel (internal, test systems, hidden from --help) stops
     after copying.
  2. Check the system and choose the backend (setup_basis.py). FLUX needs at least `vram_gb` of VRAM (model catalogue);
     below `vram_hinweis_gb` the setup warns. Below the limit the conversion stops with a hint to the path without
     conversion (a finished set, --set-uebernehmen) or `--backend cpu` (vram_pruefen). `--vram-ignorieren` computes on
     the card anyway at the user's own risk; unreadable VRAM only warns.
  3. Models: show and confirm the licence of each model, check, link or download the files (kern_rfr.modelle)
  4. ComfyUI (pinned tag, pinned GGUF nodes) as a subprocess, installed in `<bibliothek>/comfyui`
  5. For every recipe entry `erzeugen.nachrechnen` with progress (recipe `erzeugen.rfr`, descriptions from `promptdb/`):
     pixel-identical, within tolerance (kern_rfr/abnahme.py, different hardware) or rejected (the original stays).
     If none of the first PROBE_N graphics passes, the run stops. A restart skips entries that already passed (check
     values in `paket.json`, image with identical pixels). Then the 21 loading screens (kern_rfr/ladebild.py, about
     10 min) while the model is still loaded.
  6. Package after every entry: `<bibliothek>/assets/<paket>/<gebaeude>.png` plus `paket.json` (check values, times)
  7. Summer (recipe block `sommer`, kern_rfr/sommerbau.py): builds the texture package from these raw images (nation
     colour, area averaging, shadow, wall light, door) into `<paket>/hd/` (hd.json, bilder/, sommer.json)
  8. Winter (recipe block `winter`) on top of the summer package into `<paket>/hd/winter/`
  9. Install: hd.json with summer, duplicates and winter, ground masks from the recipe block `bodenmaske`
     (kern_rfr/bodenmaske.py), copy to `<spiel>/hd/<paket>/` (--spiel, in the release game/). If an entry lacks a file,
     only that entry falls back to the original (`rueckfall` in hd.json).
 10. Ground (recipe `recipe/boden/<id>.json`, kern_rfr/boden.py, no GPU, about one hour): download the CC0 sources from
     ambientCG, compute the chain up to the official ground package, check against `soll`, install to `<spiel>/hd/<id>/`
     (log `<bibliothek>/boden/boden.json`; if the build fails the original ground stays). --ohne-boden, --nur-boden
Measurement: messungen/messung-<name>-<date>.json. The SDXL set ("RfR SDXL", setup_sdxl.py) is not part of version 0.1
(SDXL_ANGEBOTEN): `--set sdxl` stops with a note, `--set auto` always means FLUX."""
import argparse
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import urllib.error
from pathlib import Path

HIER = Path(__file__).resolve().parent
R = HIER.parent
sys.path.insert(0, str(R))     # the repository and the release folder both have kern_rfr/ next to setup/ or release/
sys.path.insert(0, str(HIER))
import setup_basis as basis  # noqa: E402  (system check, backend choice, measurement, TORCH: shared with the SDXL path)
from kern_rfr import installation, layout, verknuepfung  # noqa: E402  (installation folder, package layout, shortcuts)
from kern_rfr import assetinfo, bibliothek, boden, bodenmaske, erzeugen, fertigset, ladebild, modelle, nvidia, ohneboden, rezept, s2erkennung, sommerbau, spiel as spielkopie, texte, winpython, winterbau  # noqa: E402
from kern_rfr.backend import comfyui  # noqa: E402

log = basis.log
# The SDXL set (setup_sdxl.py, diffusers) is not part of version 0.1: the release ships neither setup_sdxl.py nor the code
# it needs, so the setup neither offers nor proposes it. True brings back `--set sdxl` and the proposal below the FLUX limit
SDXL_ANGEBOTEN = False
PORT = comfyui.DIENST_PORT   # 8197, the setup's own ComfyUI (the converter starts it on the same port)
# Display names of the status words and steps (the run's files keep the German keys)
WORTE = {"erkannt": "wort.erkannt", "teilweise": "wort.teilweise", "unbekannt": "wort.unbekannt", "vorhanden": "wort.vorhanden",
        "verlinkt": "wort.verlinkt", "verlinkbar": "wort.verlinkbar", "geladen": "wort.geladen", "fehlt": "wort.fehlt",
        "kopiert": "wort.kopiert", "fertig": "wort.fertig", "ok": "wort.ok", "ohne_original": "wort.ohne_original",
        "ohne_roh": "wort.ohne_roh", "ohne_sommer": "wort.ohne_sommer", "rueckfall": "wort.rueckfall", "fehler": "wort.fehler"}
SCHRITTE = {"S2 erkennen": "schritt.s2", "Spiel": "schritt.spiel", "Modelle": "schritt.modelle",
            "ComfyUI einrichten": "schritt.comfy", "ComfyUI starten": "schritt.comfystart", "Ladebilder": "schritt.ladebilder",
            "Sommer": "schritt.sommer", "Winter": "schritt.winter", "Einsetzen": "schritt.einsetzen",
            "Boden": "schritt.boden"}


def wort(status: str) -> str:
    return texte.m(WORTE[status]) if status in WORTE else status


def zahlen(berichte: list[dict]) -> str:
    """"ok 12, original kept 3": entries per status."""
    st = {}
    for b in berichte:
        st[b["status"]] = st.get(b["status"], 0) + 1
    return ", ".join(f"{wort(k)} {n}" for k, n in sorted(st.items()))


def pfad_finden(*kandidaten: Path) -> Path | None:
    return next((p for p in kandidaten if p.exists()), None)


def lizenzen_bestaetigen(m: dict, ja: bool, nur_zeigen: bool = False) -> None:
    """Shows the model licence and asks for confirmation. `nur_zeigen` (--nur-pruefen) does not ask: the check downloads
        and stores nothing, every run that downloads models asks again."""
    log(texte.m("log.lizenz"))
    for z in modelle.lizenzanzeige(m).splitlines():
        log(z)
    if nur_zeigen:
        return
    if not ja and basis.fragen(texte.m("log.lizenz.frage"), texte.m("log.lizenz.ohne")).strip().lower() not in ("j", "ja", "y", "yes"):
        raise SystemExit(texte.m("log.lizenz.nein"))


def quelle_holen(repo: str, ref: str, ziel: Path, tag: bool = False) -> None:
    """Source code of `repo` at `ref` (tag or commit) into `ziel`. With git if available, otherwise as a ZIP from GitHub
        (`<repo>/archive/<ref>.zip`): a fresh Windows has no git, and ComfyUI does not need its history."""
    if shutil.which("git"):
        git = lambda *a: subprocess.run(["git", *a], check=True)  # noqa: E731
        if tag:
            git("clone", "--quiet", "--depth", "1", "--branch", ref, repo, str(ziel))
        else:
            git("clone", "--quiet", repo, str(ziel))
            git("-C", str(ziel), "checkout", "--quiet", ref)
        return
    import tempfile
    import urllib.request
    import zipfile
    from kern_rfr import netz
    with tempfile.TemporaryDirectory() as t:
        zp = Path(t) / "quelle.zip"
        with netz.oeffnen(urllib.request.Request(f"{repo}/archive/{ref}.zip", headers={"User-Agent": "rfr-setup"}), timeout=60) as r, \
                open(zp, "wb") as f:
            shutil.copyfileobj(r, f)
        with zipfile.ZipFile(zp) as z:
            z.extractall(Path(t) / "x")
        (oben,) = list((Path(t) / "x").iterdir())    # one folder <name>-<ref>
        ziel.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(oben), str(ziel))


VC_REDIST = "https://aka.ms/vs/17/release/vc_redist.x64.exe"   # Microsoft Visual C++ Redistributable (freely redistributable, Microsoft licence)


def windows_laufzeit(py: str, ausfuehren=subprocess.run, laden=None) -> bool:
    """Windows: PyTorch needs the Visual C++ runtime, which a fresh Windows lacks (`WinError 126 … c10.dll`). Tries
        `import torch` in the environment's Python; on this error downloads the installer from Microsoft and runs it
        (/install /passive /norestart, asks for administrator rights). Returns True if `import torch` works afterwards (or
        on other systems)."""
    if os.name != "nt":
        return True
    test = lambda: ausfuehren([py, "-c", "import torch"], capture_output=True, text=True).returncode == 0  # noqa: E731
    if test():
        return True
    import tempfile
    import urllib.request
    from kern_rfr import netz
    log(texte.m("log.vc"))
    with tempfile.TemporaryDirectory() as t:
        exe = Path(t) / "vc_redist.x64.exe"
        if laden:
            laden(VC_REDIST, exe)
        else:
            with netz.oeffnen(urllib.request.Request(VC_REDIST, headers={"User-Agent": "rfr-setup"}), timeout=60) as r, open(exe, "wb") as f:
                shutil.copyfileobj(r, f)
        ausfuehren([str(exe), "/install", "/passive", "/norestart"])
    return test()


TORCHVISION_VERSION = "0.26.0"            # matches basis.TORCH_VERSION 2.11.0 (PyTorch compatibility table), same index
TORCH_PAKETE = {"torch", "torchvision", "torchaudio"}


def torch_pins(backend: str, geraet: str = "") -> list[str]:
    """Pinned PyTorch of the backend together with the matching torchvision (ComfyUI imports it), both from the backend's index.
        `geraet` (basis.windows_rocm): AMD's packages for Windows. The pins carry no extra: they also serve as pip constraints,
        which do not allow extras."""
    if geraet:
        return [f"{n}=={basis.TORCH_ROCM_WINDOWS[n]}" for n in ("torch", "torchvision")]
    paket = basis.TORCH[backend][1]
    lokal = "+" + paket.split("+", 1)[1] if "+" in paket else ""
    return [paket, f"torchvision=={TORCHVISION_VERSION}{lokal}"]


def torch_quelle(backend: str, geraet: str = "") -> tuple[str, list[str]]:
    """→ (package index, packages to install). For AMD on Windows the packages carry the extra of the card."""
    pins = torch_pins(backend, geraet)
    if geraet:
        return basis.TORCH_ROCM_WINDOWS["index"], [p.replace("==", f"[{geraet}]==") for p in pins]
    return basis.TORCH[backend][0], pins


def ohne_torch(text: str) -> str:
    """Requirement list without torch, torchvision, torchaudio (name normalised per PEP 503, also with version, extras or
        markers). Otherwise pip would replace the pinned PyTorch of the backend with the default build from PyPI."""
    raus = []
    for z in text.splitlines():
        name = re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)", z)
        if name and not z.lstrip().startswith(("-", "#")) and re.sub(r"[-_.]+", "-", name.group(1)).lower() in TORCH_PAKETE:
            continue
        raus.append(z)
    return "\n".join(raus) + "\n"


def _entfernen(p: Path) -> None:
    """Deletes a file or folder, including read-only files on Windows (`.git/objects` of a clone)."""
    if not p.is_dir() or p.is_symlink():
        p.unlink(missing_ok=True)
        return
    if os.name == "nt":
        for x in p.rglob("*"):
            if not x.is_symlink():
                x.chmod(0o700)
    shutil.rmtree(p)


def comfy_tauschen(neu: Path, ordner: Path) -> None:
    """Puts a freshly fetched ComfyUI `neu` in place of `ordner` and keeps `ordner/models`: the setup placed the models
        (8 GB) there in the previous step."""
    ordner.mkdir(parents=True, exist_ok=True)
    for alt_ in ordner.iterdir():
        if alt_.name != "models":
            _entfernen(alt_)
    for q in sorted(neu.iterdir()):
        if q.name != "models":
            q.rename(ordner / q.name)
            continue
        for x in sorted(q.rglob("*")):   # add ComfyUI placeholders and configuration files, overwrite nothing
            z = ordner / "models" / x.relative_to(q)
            if x.is_dir():
                z.mkdir(parents=True, exist_ok=True)
            elif not (z.exists() or z.is_symlink()):
                z.parent.mkdir(parents=True, exist_ok=True)
                x.rename(z)
    _entfernen(neu)


def comfy_einrichten(wurzel: Path, backend: str, k: dict, geraet: str = "") -> tuple[Path, str]:
    """ComfyUI (tag) and GGUF nodes (commit) into `<wurzel>/comfyui`, Python environment `<wurzel>/comfyui-venv` with the
        backend's PyTorch. The requirements of ComfyUI and the nodes are installed without torch lines (`ohne_torch`) and
        with the pins as constraints (`-c`), so pip keeps the backend's PyTorch. A stamp file prevents repeating the
        installation. `geraet`: card for AMD's Windows packages (basis.windows_rocm). Returns (folder, Python)."""
    c = k["comfyui"]
    ordner, venv = wurzel / "comfyui", wurzel / "comfyui-venv"
    py = str(venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python"))
    index, pakete = torch_quelle(backend, geraet)
    stempel = {"tag": c["tag"], "gguf": c["gguf_knoten"]["commit"], "torch": pakete, "anforderungen": "ohne-torch"}
    marke = wurzel / "comfyui-stempel.json"
    if marke.is_file() and json.loads(marke.read_text(encoding="utf-8")) == stempel and Path(py).is_file():
        return ordner, py
    neu = wurzel / "comfyui-neu"
    for d in (neu, venv):
        _entfernen(d)
    wurzel.mkdir(parents=True, exist_ok=True)
    log(texte.m("log.comfy.holen", tag=c["tag"], repo=c["repo"]))
    quelle_holen(c["repo"], c["tag"], neu, tag=True)
    comfy_tauschen(neu, ordner)
    g = ordner / "custom_nodes" / "ComfyUI-GGUF"
    quelle_holen(c["gguf_knoten"]["repo"], c["gguf_knoten"]["commit"], g)
    subprocess.run([winpython.fuer_umgebung(wurzel, log), "-m", "venv", str(venv)], check=True)
    pip = [py, "-m", "pip", "install", "--disable-pip-version-check", "--progress-bar", "off", "--no-cache-dir"]
    log(texte.m("log.torch.holen", pins=" ".join(pakete), index=index))
    subprocess.run([*pip, "--index-url", index, *pakete], check=True)
    grenze = wurzel / "comfyui-torch-pins.txt"
    grenze.write_text("\n".join(torch_pins(backend, geraet)) + "\n", encoding="utf-8")
    for req in (ordner / "requirements.txt", g / "requirements.txt"):
        frei = wurzel / f"comfyui-anforderungen-{req.parent.name}.txt"
        frei.write_text(ohne_torch(req.read_text(encoding="utf-8")), encoding="utf-8")
        subprocess.run([*pip, "-r", str(frei), "-c", str(grenze)], check=True)
    if not windows_laufzeit(py):
        raise SystemExit(texte.m("log.vc.fehlt", url=VC_REDIST))
    marke.write_text(json.dumps(stempel), encoding="utf-8")
    bibliothek.config_setzen({"umgebung_entfernt": False}, wurzel)
    return ordner, py


# At the end of the conversion, free on request what the game does not need. Kept: originals, package (assets/),
# config.json, jobs of the converter.
def umgebung_teile(w: Path) -> list[Path]:
    """Compute environment and intermediate files of the conversion in library `w`: Python environment with PyTorch
        (`comfyui-venv`, about 17 GB with ROCm), ComfyUI without `models` (the model has its own prompt), Windows Python,
        ground sources and state (`boden/quellen`, `boden/arbeit`), intermediate images of the recipe entries
        (`werkbank/jobs/rezept-*`). Only what exists."""
    teile = [w / "comfyui-venv", w / "comfyui-neu", w / "comfyui-stempel.json", w / "comfyui-torch-pins.txt",
             *sorted(w.glob("comfyui-anforderungen-*.txt")), *sorted(w.glob("python-*")), w / "boden" / "quellen", w / "boden" / "arbeit"]
    c = w / "comfyui"
    if c.is_dir() and not c.is_symlink():
        teile += [x for x in sorted(c.iterdir()) if x.name != "models"]
    teile += sorted((w / "werkbank" / "jobs").glob("rezept-*"))
    return [p for p in teile if p.exists() or p.is_symlink()]


def groesse(p: Path) -> int:
    """Bytes below `p`; links do not count (their target belongs to someone else)."""
    if p.is_symlink() or not p.exists():
        return 0
    if p.is_file():
        return p.stat().st_size
    n = 0
    for wurzel_, ordner, dateien in os.walk(p):
        for d in dateien:
            f = Path(wurzel_) / d
            if not f.is_symlink():
                try:
                    n += f.stat().st_size
                except OSError:
                    pass
    return n


def modell_dateien(w: Path, m: dict) -> list[Path]:
    """Files (or links) of model `m` below `<w>/comfyui/models`."""
    mdir = w / "comfyui" / "models"
    return [mdir / d["datei"] for d in m["dateien"] if (mdir / d["datei"]).is_symlink() or (mdir / d["datei"]).is_file()]


def modell_entfernen(w: Path, m: dict) -> list[str]:
    """Deletes the model files from the library; a link is removed, its target never. → removed file names."""
    raus = []
    for f in modell_dateien(w, m):
        f.unlink()
        raus.append(str(f.relative_to(w / "comfyui" / "models")).replace("\\", "/"))
    (w / "modelle-geprueft.json").unlink(missing_ok=True)
    return raus


def umgebung_entfernen(w: Path) -> dict:
    """Deletes the compute environment and intermediate files (`umgebung_teile`) and sets the marker `umgebung_entfernt` for
        the converter. A new setup run installs everything again and skips graphics that passed (paket.json). → {entfernt, gb}"""
    teile = umgebung_teile(w)
    n = sum(groesse(p) for p in teile)
    for p in teile:
        _entfernen(p)
    bibliothek.config_setzen({"umgebung_entfernt": True}, w)
    return {"entfernt": [str(p.relative_to(w)).replace("\\", "/") for p in teile], "gb": round(n / 1e9, 1)}


def aufraeumen_befehl() -> str:
    return "setup.bat --aufraeumen" if os.name == "nt" else "./setup.sh --aufraeumen"


def aufraeumen(w: Path, m: dict, fragen: bool) -> dict:
    """At the end of the command line run: reports the space, asks y/N with `fragen` (terminal; default keep), otherwise only
        names the `--aufraeumen` command. `fragen=None` (option --aufraeumen) removes without asking. → {modell, umgebung}
        (removed)."""
    mgb = sum(groesse(f) for f in modell_dateien(w, m)) / 1e9
    ugb = sum(groesse(p) for p in umgebung_teile(w)) / 1e9
    erg = {"modell": [], "umgebung": None}
    if not modell_dateien(w, m) and not umgebung_teile(w):
        return erg
    log(texte.m("log.platz.rest", modell=round(mgb, 1), umgebung=round(ugb, 1), ordner=w))
    ja = fragen is None
    if fragen:
        try:
            ja = input(texte.m("log.platz.frage")).strip().lower() in ("j", "ja", "y", "yes")
        except EOFError:   # no terminal any more: keep
            ja = False
    if not ja:
        log(texte.m("log.platz.spaeter", befehl=aufraeumen_befehl()))
        return erg
    erg["modell"] = modell_entfernen(w, m)
    erg["umgebung"] = umgebung_entfernen(w)
    log(texte.m("log.platz.frei", gb=round(mgb + erg["umgebung"]["gb"], 1)))
    return erg


reserve_vram = comfyui.reserve_vram   # shared with the converter (kern_rfr/backend/comfyui.py)


HERSTELLER = {"rocm": "AMD", "cuda": "NVIDIA"}


def groesste_vram(sysinfo: dict | None, backend: str = "") -> float | None:
    """VRAM of the largest detected card; with `backend` rocm or cuda only cards of that vendor (machines with two cards).
        On Windows only cards the conversion can use count (basis.windows_karten)."""
    if sysinfo and os.name == "nt":
        sysinfo = {**sysinfo, "gpus": basis.windows_karten(sysinfo, backend)}
    return max((g.get("vram_gb") or 0 for g in (sysinfo or {}).get("gpus", [])
                if backend not in HERSTELLER or g.get("hersteller") == HERSTELLER[backend]), default=0) or None


VRAM_TOLERANZ = basis.VRAM_TOLERANZ   # GB: 12 GB cards report 11.9 to 12.0 GiB (mem_info_vram_total, firmware share)


def vram_pruefen(sysinfo: dict | None, m: dict, wunsch: str = "auto", sprache: str = texte.RUECKFALL) -> str | None:
    """FLUX needs at least `vram_gb` of VRAM (model catalogue). If the largest detected card is below, the setup stops with a
        hint to a finished set (or the SDXL set, SDXL_ANGEBOTEN) instead of silently continuing (backend_waehlen would otherwise pick the CPU without asking).
        No problem with `--backend cpu` (deliberately on the processor) or without a card of known VRAM (bewerten warns
        then). → text of the problem or None."""
    noetig, gr = m.get("vram_gb"), groesste_vram(sysinfo, wunsch)
    if not noetig or wunsch == "cpu" or gr is None or gr >= noetig - VRAM_TOLERANZ:
        return None
    return _vram_text("sys.vram.flux", sprache, name=m.get("name", ""), noetig=noetig, gb=gr)


VRAM_SDXL = {"sys.vram.flux": "sys.vram.flux.sdxl", "sys.vram.unbekannt": "sys.vram.unbekannt.sdxl",
             "sys.vram.knapp": "sys.vram.knapp.sdxl"}   # with the hint to the SDXL set (SDXL_ANGEBOTEN, Linux only)


def _vram_text(schluessel: str, sprache: str, **werte) -> str:
    return texte.t(VRAM_SDXL[schluessel] if SDXL_ANGEBOTEN and os.name != "nt" else schluessel, sprache, **werte)


def vram_knapp(sysinfo: dict | None, m: dict, wunsch: str = "auto") -> bool:
    """The largest detected card meets `vram_gb` but is below `vram_hinweis_gb` of the catalogue. FLUX was measured there only
        under a hard 6 GiB limit on a 16 GB card, not on a real 8 GB card: a warning, not a block. Not with `--backend cpu`
        or unknown VRAM (they have their own messages)."""
    hinweis, gr = m.get("vram_hinweis_gb"), groesste_vram(sysinfo, wunsch)
    return (bool(hinweis) and wunsch != "cpu" and gr is not None and not vram_pruefen(sysinfo, m, wunsch)
            and gr < hinweis - VRAM_TOLERANZ)


def system_bewerten(sysinfo: dict, wunsch: str, m: dict, sprache: str = texte.RUECKFALL,
                   ignorieren: bool = False, ram_ignorieren: bool = False) -> tuple[str, list[str], list[str]]:
    """Backend, problems and warnings for model `m` (command line and user interface): like the SDXL path, but with the VRAM
        limit of the model instead of MIN from setup_basis. → (backend, probleme, warnungen).
        `ignorieren` (`--vram-ignorieren`, "install anyway" in the user interface) turns the VRAM block into a warning and
        computes on the card. If the VRAM of an AMD or NVIDIA card cannot be read, the setup only warns and computes on the
        card (otherwise drivers that misreport memory would lock users out).
        `ram_ignorieren` (`--ram-ignorieren`): too little RAM only warns (page file). On Windows a machine without a supported
        card is blocked (`umwandlung_windows`), the processor computes only on request (`--backend cpu`)."""
    if grund := umwandlung_windows(sprache, wunsch, sysinfo=sysinfo):
        return "cpu" if wunsch == "auto" else wunsch, [grund], []   # nothing is computed, so no further messages
    noetig, gr = m.get("vram_gb"), groesste_vram(sysinfo, wunsch)
    if os.name == "nt" and wunsch != "cpu":
        sysinfo = {**sysinfo, "gpus": basis.windows_karten(sysinfo, wunsch)}
    karten = [g for g in sysinfo.get("gpus", []) if g.get("hersteller") in ("AMD", "NVIDIA")]
    unbekannt = bool(noetig) and wunsch != "cpu" and gr is None and bool(karten)
    wahl = sysinfo
    if ignorieren or unbekannt:   # only for the backend choice: every AMD/NVIDIA card counts as large enough
        wahl = {**sysinfo, "gpus": [{**g, "vram_gb": 1e6 + (g.get("vram_gb") or 0)} if g in karten and (ignorieren or g.get("vram_gb") is None) else g
                                    for g in sysinfo.get("gpus", [])]}
    backend = basis.backend_waehlen(wahl, wunsch, noetig)
    probleme, warnungen = basis.bewerten({**wahl, "ram_gb": None} if ram_ignorieren else wahl, backend, noetig)
    if ram_ignorieren and (sysinfo.get("ram_gb") or 0) < basis.MIN["ram_gb"] - 0.5:
        warnungen = [*warnungen, texte.t("sys.ram.ignoriert", sprache, gb=sysinfo.get("ram_gb"), noetig=basis.MIN["ram_gb"])]
    if backend == "cuda":
        if "nvidia_karten" not in sysinfo:   # also written to the measurement file (driver for the quick test)
            sysinfo["nvidia_karten"] = nvidia.abfragen()
        schluessel, werte = nvidia.bewerten(sysinfo["nvidia_karten"], os.name)
        if schluessel:
            (warnungen if schluessel == "sys.nvidia.treiber_empfohlen" else probleme).append(texte.t(schluessel, sprache, **werte))
    v = vram_pruefen(sysinfo, m, wunsch, sprache)
    if unbekannt:
        warnungen = [*warnungen, _vram_text("sys.vram.unbekannt", sprache, name=m.get("name", ""), noetig=noetig)]
    if v and ignorieren:
        return backend, probleme, [*warnungen, texte.t("sys.vram.ignoriert", sprache, name=m.get("name", ""), noetig=noetig,
                                                       gb=gr)]
    if vram_knapp(sysinfo, m, wunsch):   # between vram_gb and vram_hinweis_gb: a warning, not a block
        warnungen = [*warnungen, _vram_text("sys.vram.knapp", sprache, name=m.get("name", ""), gb=gr,
                                         hinweis=m.get("vram_hinweis_gb"))]
    return backend, [*probleme, v] if v else probleme, warnungen


# Path "install a finished set" and playing: copying and checking need no generator. The game itself needs about 2 GB,
# plus Windows: below 4 GB only a warning, never a block. GPU and VRAM do not count on this path (a GeForce 940M with
# 4 GB plays at 20 fps). The 10 GB of MIN apply to the conversion only.
SPIEL_RAM_GB = 4


def spiel_bewerten(sysinfo: dict, sprache: str = texte.RUECKFALL) -> tuple[list[str], list[str]]:
    """System check for the path without conversion (install a set, play). → (probleme, warnungen); probleme is always empty."""
    ram = sysinfo.get("ram_gb")
    if ram is not None and ram < SPIEL_RAM_GB - 0.5:   # 0.5 GB margin as in basis.bewerten (8 GB reports as 7.9)
        return [], [texte.t("sys.spiel.ram", sprache, gb=ram, noetig=SPIEL_RAM_GB)]
    return [], []


def set_waehlen(sysinfo: dict | None, m: dict, wunsch: str = "auto", ignorieren: bool = False) -> str:
    """`--set auto` (default): FLUX. Only with SDXL_ANGEBOTEN the SDXL set if the largest detected card is below the FLUX
        limit (as in vram_pruefen); below the limit FLUX otherwise stops in the system check with the hint to a finished set.
        FLUX stays with `--backend cpu`, `--vram-ignorieren` and unknown VRAM (then the player decides or system_bewerten
        warns). → "flux" | "sdxl"."""
    return "sdxl" if SDXL_ANGEBOTEN and not ignorieren and vram_pruefen(sysinfo, m, wunsch) else "flux"


def sdxl_argumente(a, spiel: Path | None) -> list[str]:
    """`--set sdxl`: command line of the SDXL path (setup/setup_sdxl.py) from the options of this setup. Without a game folder
        (in the repository) `--ohne-spiel`, otherwise the set goes to `<spiel>/hd/oshd/` next to FLUX and the self-made set."""
    args = []
    for opt, wert in (("--s2", a.s2), ("--nur", a.nur), ("--backend", a.backend), ("--rechner", a.rechner),
                      ("--modelle-von", a.modelle_von), ("--spiel", spiel)):
        if wert not in (None, ""):
            args += [opt, str(wert)]
    return args + [f for f, an in (("--nur-pruefen", a.nur_pruefen), ("--ja", a.ja), ("--lan", a.lan), ("--ohne-spiel", spiel is None)) if an]


FRIST_GPU, FRIST_CPU = comfyui.FRIST_GPU, comfyui.FRIST_CPU   # seconds per image (processor: 15 minutes to hours)


def dienst_starten(ordner: Path, py: str, log_datei: Path, frist: float = 300, backend: str = "", vram_gb: float | None = None,
                   merken: Path | None = None):
    """Starts the setup's ComfyUI on PORT (`comfyui.dienst_starten`, the same path as in the asset converter). With `merken`
        (library) it then writes the marker `comfyui-dienst.json`, from which the converter starts the same ComfyUI with the
        same options."""
    p, be = comfyui.dienst_starten(ordner, py, log_datei, frist, backend, vram_gb, port=PORT, log=log)
    if merken is not None:
        comfyui.dienst_merken(merken, ordner, py, backend, vram_gb)
    return p, be


FELDER = ("gebaeude", "seed", "ergebnis", "grund", "messwerte", "prompt_ok", "pixel_gleich_rezept", "innerhalb_toleranz",
          "ergebnis_pixel_sha256", "eintrag_sha256", "sekunden", "fehler", "uebersprungen")
ERGEBNISSE = {"pixelgleich": "erg.pixelgleich", "toleranz": "erg.toleranz", "abgelehnt": "erg.abgelehnt", "fehler": "erg.fehler"}
PROBE_N = 5   # after this many computed graphics without a single pass the conversion stops (instead of computing for hours)


class ProbeFehler(SystemExit):
    """None of the first PROBE_N graphics passed the acceptance check: this machine computes fundamentally differently."""


def zaehlen(eintraege: list[dict]) -> dict[str, int]:
    """Number of entries per result (ERGEBNISSE)."""
    return {k: sum(1 for e in eintraege if e.get("ergebnis") == k) for k in ERGEBNISSE}


def ergebnis_text(b: dict, sprache: str = texte.RUECKFALL) -> str:
    """One sentence on the report of an entry (command line and log of the user interface)."""
    z = texte.t(ERGEBNISSE.get(b.get("ergebnis"), "erg.fehler"), sprache, grund=b.get("grund") or "", fehler=b.get("fehler") or "")
    return f"{texte.t('erg.schon', sprache)}, {z}" if b.get("uebersprungen") else z


def summe_text(p: dict, sprache: str = texte.RUECKFALL) -> str:
    """Summary of the package (`paket_schreiben`) at the end of the conversion."""
    return texte.t("erg.summe", sprache, ok=p["ok"], gesamt=p["gesamt"], **{k: p[k] for k in ERGEBNISSE})


def paket_laden(paket: Path) -> dict[str, dict]:
    """Entries of the existing `paket.json` per building (basis for resuming); missing or broken: empty."""
    try:
        d = json.loads((paket / "paket.json").read_text(encoding="utf-8"))
        return {e["gebaeude"]: {"ergebnis": "pixelgleich" if e.get("innerhalb_toleranz") else "abgelehnt", **e}   # older format
                for e in d.get("eintraege", []) if isinstance(e, dict) and isinstance(e.get("gebaeude"), str)}
    except (OSError, ValueError, AttributeError):
        return {}


def paket_schreiben(paket: Path, berichte: list[dict], rezept_sha: str, nur: int | None) -> dict:
    """Writes `paket.json` with the check values of all reports atomically (first `.tmp`, then rename). `umwandeln` stores
        the images."""
    paket.mkdir(parents=True, exist_ok=True)
    eintraege = [{k: b.get(k) for k in FELDER} for b in berichte]
    d = {"format": "rfr-paket", "version": 1, "rezept_sha256": rezept_sha, "nur": nur, "zeit": time.strftime("%FT%T"),
         "ok": sum(1 for e in eintraege if e["innerhalb_toleranz"]), "gesamt": len(eintraege), **zaehlen(eintraege),
         "eintraege": eintraege}
    tmp = paket / "paket.json.tmp"
    tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, paket / "paket.json")
    return d


def umwandeln(eintraege: list[dict], be, orig: Path, db: Path, werkbank: Path, paket: Path, rezept_sha: str, nur: int | None,
              sprache: str = texte.RUECKFALL):
    """For every recipe entry: take over entries that already passed (`erzeugen.schon_fertig`: check values from
        `paket.json`, image with identical pixels), otherwise recompute. After every entry the image and `paket.json` are
        written atomically; entries of the old `paket.json` not visited yet stay in it, so an abort only loses the running
        entry. Yields per entry (index, entry, report, package data). If none of the first PROBE_N computed graphics passes
        and no passed one exists from an earlier run, the run ends with ProbeFehler."""
    paket.mkdir(parents=True, exist_ok=True)
    frueher = paket_laden(paket)
    berichte = []
    for i, e in enumerate(eintraege):
        ziel = paket / f"{e['gebaeude']}.png"
        if erzeugen.schon_fertig(e, frueher.get(e["gebaeude"]), ziel):
            b = {**frueher[e["gebaeude"]], "uebersprungen": True}
        else:
            b = erzeugen.nachrechnen(e, None, orig / f"{e['gebaeude']}.png", be, db, werkbank)
            b["eintrag_sha256"] = erzeugen.eintrag_sha256(e)
            if b.get("datei") and b.get("innerhalb_toleranz"):
                tmp = ziel.with_name(ziel.name + ".tmp")
                shutil.copyfile(b["datei"], tmp)
                os.replace(tmp, ziel)
            else:
                ziel.unlink(missing_ok=True)   # no old image for an entry that did not pass
        berichte.append(b)
        rest = [frueher[x["gebaeude"]] for x in eintraege[i + 1:] if x["gebaeude"] in frueher]
        stand = paket_schreiben(paket, berichte + rest, rezept_sha, nur)
        yield i, e, b, stand
        if len(berichte) >= PROBE_N and i + 1 < len(eintraege) and not stand["ok"]:
            raise ProbeFehler(texte.t("erg.probe", sprache, n=len(berichte), letzte=ergebnis_text(b, sprache),
                                      pfad=paket / "paket.json"))


def ladebilder(paket: str, db: Path, s2: Path, paket_dir: Path, be, nur: int | None = None, fort=None) -> dict:
    """Loading screens (recipe part `ladebild`, needs the running model) into `<paket>/hd/`; `nur` limits as for the
        buildings. A missing one keeps the original (not an error of the run)."""
    o = _rezept_ordner(paket)
    rz = ladebild.rezept_laden(o, db) if o else None
    z = {"ok": 0, "gesamt": 0}
    if rz:
        rz = {**rz, "eintraege": rz["eintraege"][:nur] if nur else rz["eintraege"]}
        z["gesamt"] = len(rz["eintraege"])
        for i, e, st in ladebild.bauen(rz, lambda rel: s2erkennung._finde(s2, rel), paket_dir / "hd", be):
            z["ok"] += st in ("ok", "fertig")
            log(texte.m("log.ladebild", i=i + 1, n=z["gesamt"], name=e["archiv"], zustand=wort(st)))
            if fort:
                fort(i + 1, z["gesamt"])
    return z


def _rezept_ordner(paket: str) -> Path | None:
    idx = pfad_finden(R / layout.REZEPT / "index.json", R / "deploy" / "pakete" / paket / "index.json")
    return idx.parent if idx else None


def _rttr_assets(rttr: str | None) -> Path | None:
    return Path(rttr).expanduser() if rttr else pfad_finden(R / layout.SPIEL / "share" / "s25rttr" / "RTTR" / "assets",
                                                            R / layout.SPIEL / "RTTR" / "assets",   # Windows release
                                                            R / "build" / "rttr" / "share" / "s25rttr" / "RTTR" / "assets")


def winter_vorbereiten(paket: str, s2: Path, rttr: str | None = None) -> dict:
    """Recipe block `winter` (recipe/ in the release, otherwise deploy/pakete/<paket>/), originals from the Settlers II
        installation and the game's RttR archives (Babylonians, add-ons: `--rttr`, otherwise
        game/share/s25rttr/RTTR/assets) and the check of the originals against the recipe (`winterbau.plan_pruefen`).
        Without the block: no recipes."""
    o = _rezept_ordner(paket)
    if o is None:
        return {"kopf": {}, "rezepte": [], "orig": {}, "fehler": [], "rttr": None}
    kopf, rez = winterbau.rezept_laden(o)
    ob = ohneboden.rezept_laden(o)   # originals without ground: same originals, no model
    ra = _rttr_assets(rttr)
    archive = winterbau.benoetigte_archive(rez) | ohneboden.archive(ob)
    orig = winterbau.originale_lesen(s2, archive, ra) if archive else {}
    return {"kopf": kopf, "rezepte": rez, "orig": orig, "rttr": ra, "ohneboden": ob,
            "fehler": winterbau.plan_pruefen(rez, {k: o.sha for k, o in orig.items()})}


def sommer_vorbereiten(paket: str, s2: Path, rttr: str | None = None) -> dict:
    """Recipe block `sommer`, originals per `datei_original` (Settlers II and RttR archives), palette, check against the
        recipe (`sommerbau.plan_pruefen`). Without the block: block None (no package build, winter works on the raw images)."""
    o = _rezept_ordner(paket)
    kopf, block = sommerbau.rezept_laden(o) if o else ({}, None)
    if not block:
        return {"kopf": kopf, "block": None, "orig": {}, "pal": None, "fehler": []}
    orig = sommerbau.originale_lesen(s2, block, _rttr_assets(rttr))
    return {"kopf": kopf, "block": block, "orig": orig, "pal": sommerbau.palette(s2),
            "fehler": sommerbau.plan_pruefen(block, orig)}


def rttr_eingaenge(sommer: dict, orig: Path, eintraege: list[dict]) -> tuple[list[dict], dict]:
    """Places input images for recipe buildings with an RttR original (Babylonians, charburner, add-on indices, add-on
        catapults) next to the Settlers II sprites (`sommerbau.rttr_eingaenge_ablegen`, the same reader as summer and
        winter). Entries whose input is missing (RttR archives not found, `--rttr`) are skipped instead of counted as
        deviations. → (entries, report)."""
    if not sommer.get("block"):
        return eintraege, {"abgelegt": 0, "fehlt": []}
    r = sommerbau.rttr_eingaenge_ablegen(sommer["block"], sommer["orig"], orig)
    weg = {i.replace("/", "_") for i in r["fehlt"]}
    return [e for e in eintraege if e["gebaeude"] not in weg], {**r, "uebersprungen": sum(e["gebaeude"] in weg for e in eintraege)}


def winter_probe(v: dict, paket: Path, n: int, sv: dict | None = None) -> int:
    """Test only (`--winter-probe N`): for the first N winter recipes with originals a substitute raw image without the
        model, only where the package has none yet. With block `sommer`: original × master factor (nearest neighbour) as the
        raw image of the stage, otherwise original ×4 as the summer image. Summer, winter and installation then run on it."""
    from PIL import Image
    paket.mkdir(parents=True, exist_ok=True)
    geb = {g["id"]: g for g in sv["block"]["gebaeude"]} if sv and sv.get("block") else {}
    k = 0
    for r in v["rezepte"]:
        so = r["sommer"]
        sid = f"{so['archiv']}/{so['index']}"
        if k >= n or (r["ziele"][0]["archiv"], r["ziele"][0]["index"]) not in v["orig"]:
            continue
        if geb:
            g = geb.get(sid)
            o = sommerbau.waehlen(sv["orig"], g["ziel"]) if g else None
            f, ziel = (g or {}).get("master_faktor", 1), sommerbau.roh_datei(paket, g) if g else None
        else:
            o, f, ziel = v["orig"].get((so["archiv"], so["index"])), r["faktor"], paket / f"{so['archiv']}_{so['index']}.png"
        if o is None:
            continue
        if not ziel.exists():
            b, h = o.groesse
            Image.fromarray(o.rgba, "RGBA").resize((b * f, h * f), Image.NEAREST).save(ziel)
        k += 1
    return k


def sommer_lauf(sv: dict, paket: Path) -> dict:
    """Builds the summer package from the raw images in `paket` into `paket/hd/` (resumed via `sommer.json`), plus hd.json
        with summer and duplicates (input of the winter step). Returns the last state of `sommer.json`."""
    hd_dir = paket / "hd"
    d = {"ok": 0, "gesamt": 0, "gleich_soll": 0, "eintraege": []}
    n = len(sv["block"]["gebaeude"])
    for i, g, b, d in sommerbau.bauen(sv["block"], sv["orig"], sv["pal"], paket, hd_dir, {"rezept": sv["kopf"].get("id")}):
        if (b["status"] == "ok" and not b.get("uebersprungen")) or (i + 1) % 50 == 0:
            zustand = wort(b["status"]) if b["status"] != "ok" else \
                texte.m("log.gleich") if b.get("soll") and all(b["soll"].values()) else texte.m("log.eigen")
            log(texte.m("log.sommer.eintrag", i=i + 1, n=n, id=g["id"],
                        zustand=zustand + (f" ({wort('fertig')})" if b.get("uebersprungen") else "")))
    sommerbau.hd_json(hd_dir, sv["kopf"], d["eintraege"], sv["block"])
    log(texte.m("log.sommer.summe", ok=d["ok"], gesamt=d["gesamt"], gleich=d["gleich_soll"], zahlen=zahlen(d["eintraege"])))
    return d


def _sommerquelle(v: dict, paket: Path, sv: dict | None):
    """(Summer source, target folder) of the winter step: the built summer package (`paket/hd/hd.json`), otherwise the images
        `<archiv>_<index>.png` in the package."""
    hd_dir = paket / "hd"
    if sv and sv.get("block") and (hd_dir / "hd.json").is_file():
        return sommerbau.SommerPaket(hd_dir, json.loads((hd_dir / "hd.json").read_text(encoding="utf-8")),
                                     v["rezepte"]), hd_dir / "winter"
    return winterbau.SommerSetup(paket, v["orig"]), paket


def winter_umwandeln(v: dict, paket: Path, sv: dict | None = None):
    """Winter versions (buildings, shadows, doors) from the summer images of the package, without model or GPU, resumable
        (`winterbau.schon_fertig`); result `winter.json` in the winter folder. Yields per recipe (index, recipe, report,
        state)."""
    kopf = {"rezept": v["kopf"].get("id"), "wandlicht_prozent": v["kopf"].get("wandlicht_prozent"),
            "originale_fehlen": len(v["fehler"])}
    quelle, ziel = _sommerquelle(v, paket, sv)
    yield from winterbau.bauen(v["rezepte"], v["orig"], quelle, ziel, kopf)


def winter_lauf(v: dict, paket: Path, sv: dict | None = None) -> dict:
    """Winter step of the command line with one line per recipe; returns the last state of `winter.json`."""
    d = {"ok": 0, "gesamt": 0, "tueren": 0, "eintraege": []}
    for i, r, b, d in winter_umwandeln(v, paket, sv):
        zustand = wort("fertig" if b.get("uebersprungen") else b["status"])
        if b["status"] == "ok" or (i + 1) % 25 == 0:
            log(texte.m("log.winter.eintrag", i=i + 1, n=len(v["rezepte"]), id=b["ziel"],
                        zustand=zustand + (f" ({b['fehler']})" if b.get("fehler") else "")))
    log(texte.m("log.winter.summe", ok=d["ok"], gesamt=d["gesamt"], tueren=d["tueren"], zahlen=zahlen(d["eintraege"])))
    return d


def umwandlung_windows(sprache: str = texte.RUECKFALL, wunsch: str = "auto", sdxl: bool = False, plattform: str | None = None,
                       sysinfo: dict | None = None) -> str | None:
    """Reason why the conversion is not possible on this Windows machine, otherwise None. On Windows FLUX computes on NVIDIA,
        on AMD cards with released packages (kern_rfr/amd.py) or explicitly on the processor (`--backend cpu`). Not supported:
        older AMD cards, Intel, and the SDXL path (setup_sdxl.py: killpg, cp, chmod), which is Linux-only."""
    if (plattform or os.name) != "nt":
        return None
    if sdxl:
        return texte.t("sys.windows.sdxl", sprache)
    if wunsch not in ("auto", "rocm"):
        return None
    s = sysinfo or basis.system_erfassen()
    if basis.windows_karten(s, wunsch):
        return None
    namen = [g["name"] for g in s["gpus"] if g.get("hersteller") == "NVIDIA"]
    if namen and wunsch == "auto" and not s["nvidia"]:
        return texte.t("sys.nvidia.ohne_treiber", sprache, name=namen[0])
    return texte.t("sys.windows.ohne_karte", sprache, karte=", ".join(g["name"] for g in s["gpus"]) or "–")


def langpfade_aktiv() -> bool:
    """Windows: `LongPathsEnabled` in the registry (otherwise MAX_PATH = 260 characters applies)."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\FileSystem") as k:
            return bool(winreg.QueryValueEx(k, "LongPathsEnabled")[0])
    except (ImportError, OSError):
        return False


def spiel_ordner(angabe: str | None) -> Path | None:
    """Target of the installation: `--spiel`, otherwise the game/ folder of the release folder (with recipe/), never in the
        repository (the developer's own game lives there)."""
    if angabe:
        return Path(angabe).expanduser()
    return R / layout.SPIEL if (R / layout.REZEPT / "index.json").is_file() and (R / layout.SPIEL).is_dir() else None


def release_spiel() -> Path | None:
    """`game/` of the release folder (source of the installation); None in the repository."""
    return R / layout.SPIEL if (R / layout.REZEPT / "index.json").is_file() and (R / layout.SPIEL).is_dir() else None


def release_version() -> str:
    try:
        return str(json.loads((R / "VERSION.json").read_text(encoding="utf-8")).get("erstellt", ""))
    except (OSError, ValueError):
        return ""


def installieren(ziel: Path, w: Path | None = None, melden=None, fortschritt=None) -> dict:
    """Installs or updates the game from `game/` of the release to `ziel` (kern_rfr/installation.py) and stores the location
        in the library (proposed on the next setup). InstallationsFehler: message for the player."""
    quelle = release_spiel()
    if quelle is None:
        raise installation.InstallationsFehler(texte.m("inst.kein_release"))
    b = installation.installieren(quelle, ziel, melden or log, fortschritt, release_version())
    if b["status"] == "aktualisiert":   # shortcuts of an earlier release may point to a launcher that no longer exists
        for z in verknuepfung.zeilen(verknuepfung.nachziehen(Path(b["ziel"]))):
            (melden or log)(z)
    bibliothek.config_setzen({"installation": str(ziel)}, w)
    return b


def verknuepfungen_lesen(text: str | None) -> dict:
    """`--verknuepfungen startmenue,desktop` or `keine` → {"startmenue": bool, "desktop": bool}."""
    teile = {x.strip() for x in (text or "").split(",") if x.strip()}
    if teile - {*verknuepfung.ARTEN, "keine", "beide"}:
        raise SystemExit(texte.m("vk.option", wert=text))
    return {a: "beide" in teile or a in teile for a in verknuepfung.ARTEN}


def verknuepfen(spiel: Path | None, wahl: dict, explizit: bool) -> Path | None:
    """After installation: if a graphics set is in the game (`spiel.grafikset`), creates shortcuts according to `wahl` (only
        with --ziel or --verknuepfungen, `explizit`) and names the start file. Without a graphics set none of this, only the
        note that without the graphics only Return to the Roots starts, with an error message. → start file or None."""
    if spiel is None:
        return None
    if not spielkopie.grafikset(spiel):
        log(texte.m("log.ohne_grafik"))
        return None
    start = spielkopie.start_datei(spiel)
    if start is None:
        return None
    if any(wahl.values()) or explizit:
        for z in verknuepfung.zeilen(verknuepfung.setzen(spiel, wahl)):
            log(z)
    log(texte.m("log.set.start", start=start))
    return start


def spiel_bereit(s2: Path, spiel: Path | None) -> dict:
    """Original data into the game folder (kern_rfr/spiel.py). Without a game folder or without a start script in it (e.g.
        --spiel pointing to an empty folder, tests) nothing happens. Errors abort: without DATA and GFX the game cannot start."""
    if spiel is None or spielkopie.start_datei(spiel) is None:
        return {"status": "ohne_spiel"}
    try:
        e = spielkopie.s2_einsetzen(s2, spiel)
    except OSError as f:
        raise SystemExit(texte.m("log.spiel.fehler", fehler=f))
    log(texte.m("log.spiel", status=wort(e["status"]), dateien=e["dateien"], mb=e["mb"]))
    e["figuren"] = figuren_einsetzen(s2, spiel)
    return e


def figuren_einsetzen(s2: Path, spiel: Path) -> dict:
    """Build the Babylonian figures from the S2 copy and Spikeone's artwork and install them into
    `<RTTR>/assets/overrides/` (kern_rfr/babylonier/bau.py). Only installed if every file matches the reference; otherwise,
    without the artwork or on an error, the game keeps the Roman figures (no abort)."""
    from kern_rfr.babylonier import bau
    daten = pfad_finden(R / layout.FIGUREN / "babylonier", R / "deploy" / "babylonier")
    rttr = bau.rttr_ordner(spiel)
    try:
        e = bau.einsetzen(s2, daten, rttr) if daten else {"status": "ohne_daten"}
    except (OSError, ValueError) as f:   # damaged artwork, missing or broken S2 archive (lst.LstFehler)
        e = {"status": "fehler", "fehler": str(f)}
    if e["status"] in ("eingesetzt", "vorhanden"):
        log(texte.m("log.figuren", n=e["gleich"]))
    else:
        grund = e.get("fehler") or (f"{e['gleich']}/{e['bilder']}" if e["status"] == "abweichend" else e["status"])
        log(texte.m("log.figuren.aus", grund=grund))
    return e


def katalog_einsetzen(spiel: Path) -> int:
    """Copies `recipe/assetkatalog.json` of the release (shipped ready-made, names and numbers only) to
        `<spiel>/hd/assetkatalog.json`: the index for the asset viewer; without it the game shows "No list of the graphics".
        → number of groups, 0 without the file (the setup reports it then)."""
    quelle = R / layout.REZEPT / assetinfo.KATALOG_DATEI
    if not quelle.is_file():
        log(texte.m("log.katalog.fehlt", datei=assetinfo.KATALOG_DATEI))
        return 0
    ziel = spiel / "hd" / assetinfo.KATALOG_DATEI
    ziel.parent.mkdir(parents=True, exist_ok=True)
    neu = ziel.with_name(ziel.name + ".neu")
    shutil.copyfile(quelle, neu)
    os.replace(neu, ziel)
    return len(json.loads(ziel.read_text(encoding="utf-8")).get("gruppen", []))


def bodenmaske_lauf(sv: dict, hd_dir: Path, d: dict, paket_id: str) -> dict:
    """Attaches ground masks from the recipe block `bodenmaske` (kern_rfr/bodenmaske.py) to the entries of `d` and rewrites
        hd.json. Without the block or without the original the graphic stays without a mask (no abort)."""
    o = _rezept_ordner(paket_id)
    b = bodenmaske.rezept_laden(o) if o else None
    if not b:
        return {"ok": 0, "gleich_soll": 0, "gesamt": 0}
    ber = bodenmaske.anwenden(b, hd_dir, d, bodenmaske.original_aus(sv["orig"]), sv["pal"])
    spielkopie.hd_schreiben(hd_dir, d)
    (hd_dir / "bodenmaske.json").write_text(json.dumps(ber, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    log(texte.m("log.maske", ok=ber["ok"], gesamt=ber["gesamt"], gleich=ber["gleich_soll"])
        + (texte.m("log.maske.ohne", n=len(ber["ohne"]), id=ber["ohne"][0]["id"], grund=ber["ohne"][0]["grund"]) if ber["ohne"] else "")
        + (f" ({ber['grund']})" if ber.get("grund") else ""))
    return ber


def einsetzen(sv: dict, v: dict, paket: Path, spiel: Path | None, paket_id: str, erzeugen_e: list[dict] | None = None) -> dict:
    """Writes hd.json of the package with summer, duplicates and winter, and assetinfo.json (asset info in the game, taken
        from the provenance, the entries `erzeugen_e` of the generation stage and the winter recipes), and copies them to
        `<spiel>/hd/<paket_id>/` (first `<paket_id>.neu`, then rename, so the game never sees half a package). Without a
        game only the two files in the package."""
    hd_dir = paket / "hd"
    s = sommerbau.laden(hd_dir)
    w = winterbau.laden(hd_dir / "winter")
    we = sommerbau.winter_eintraege(v["rezepte"], {"eintraege": list(w.values())}, v["orig"], "winter") if w else []
    oe, ob_ber = ohneboden.setup_eintraege(v.get("ohneboden"), v["orig"], sv.get("pal"), hd_dir)
    if ob_ber:
        log(texte.m("log.ohneboden", n=len(oe), gesamt=len(ob_ber), gleich=sum(1 for b in ob_ber if b.get("gleich_soll"))))
    d = sommerbau.hd_json(hd_dir, sv["kopf"], list(s.values()), sv["block"], we + oe + ladebild.hd_eintraege(hd_dir))
    bm = bodenmaske_lauf(sv, hd_dir, d, paket_id)
    # a missing file makes only this entry fall back to the original (no abort), logged in hd.json
    rueck = sommerbau.einsetzbar(hd_dir, d)
    if rueck:
        log(texte.m("log.ein.rueck", n=len(rueck), stelle=rueck[0]["stelle"]))
    dateien = sorted({x for e in d["eintraege"] for x in [*e["ebenen"].values(), (e.get("schatten") or {}).get("bild"),
                                                          e.get("licht"), *(e.get(f) for f in bodenmaske.FELDER)] if x})
    info = assetinfo.paket_info(hd_dir, {"erzeugen": erzeugen_e or [], "winter": v["rezepte"]})
    assetinfo.schreiben(hd_dir / assetinfo.INFO_DATEI, info)
    erg = {"eintraege": len(d["eintraege"]), "winter": len(we), "dateien": len(dateien), "assetinfo": len(info["eintraege"]),
           "rueckfall": len(d.get("rueckfall", [])), "ohneboden": len(oe), "ziel": "", "bodenmaske": bm["ok"], "bodenmaske_gleich": bm["gleich_soll"]}
    if spiel is None:
        log(texte.m("log.ein.ohne", ordner=hd_dir))
        return erg
    ziel = spiel / "hd" / paket_id
    neu = ziel.with_name(ziel.name + ".neu")
    shutil.rmtree(neu, ignore_errors=True)
    for x in ["hd.json", assetinfo.INFO_DATEI, *dateien]:
        (neu / x).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(hd_dir / x, neu / x)
    alt_ = ziel.with_name(ziel.name + ".alt")
    shutil.rmtree(alt_, ignore_errors=True)
    if ziel.exists():
        os.replace(ziel, alt_)
    os.replace(neu, ziel)
    shutil.rmtree(alt_, ignore_errors=True)
    fertigset.alte_ablagen_entfernen(spiel / "hd", paket_id)
    erg["ziel"] = str(ziel)
    erg["katalog"] = katalog_einsetzen(spiel)
    log(texte.m("log.ein", eintraege=erg["eintraege"], winter=erg["winter"], dateien=erg["dateien"], ziel=ziel))
    return erg


def boden_rezept() -> dict | None:
    """Recipe of the official ground package `boden.OFFIZIELL` (release: recipe/boden/, repository: deploy/boden/). An empty
        hd_ground_package_id means exactly this package in the game (fork constant DEFAULT_GROUND_PACKAGE_ID). None without
        a matching recipe."""
    for d in (R / layout.REZEPT / "boden", R / "deploy" / "boden"):
        f = d / f"{boden.OFFIZIELL}.json"
        if f.is_file():
            rz = json.loads(f.read_text(encoding="utf-8"))
            if rz.get("format") == boden.REZEPT_FORMAT and rz.get("id") == boden.OFFIZIELL:
                return rz
    return None


def boden_lauf(w: Path, spiel: Path | None, probe: bool = False, laden=None) -> dict:
    """Ground package from the recipe: download and check the sources, compute the chain (resumable), compare with `soll`,
        install to `<spiel>/hd/<id>/` (first `.neu`, then rename). Errors → status `rueckfall`, the game keeps the original
        ground. probe: only the test texture (test systems). Log `<w>/boden/boden.json`."""
    rz = boden_rezept()
    if rz is None:
        log(texte.m("log.boden.ohne"))
        return {"status": "ohne_rezept"}
    bd = w / "boden"
    prot = {"id": rz["id"], "status": "", "zeit": time.strftime("%FT%T")}
    boden.QUELLEN[:] = [bd / "quellen"]
    try:
        benoetigt = boden.quellen_fuer_art(rz["probe"]["art"]) if probe else list(rz["quellen"])
        boden.quellen_laden(benoetigt, ziel=bd / "quellen", laden=laden)
        prot["quellen_abweichend"] = [x for x in boden.quellen_abgleich(rz) if x in benoetigt]
        if prot["quellen_abweichend"]:
            log(texte.m("log.boden.quellen", liste=prot["quellen_abweichend"]))
        if probe:
            pr = boden.probe_bauen(rz, bd / "arbeit")
            prot.update(status="probe", probe=pr)
            log(texte.m("log.boden.probe", art=pr["art"], zustand=texte.m("log.gleich") if pr["gleich"] else texte.m("log.eigen")))
            return {"status": "probe", "gleich": pr["gleich"]}
        paket = boden.kette_bauen(rz["id"], bd / "arbeit", melden=log)
        ab = boden.abgleich(rz, paket)
        prot.update(status="ok", abgleich=ab)
        log(texte.m("log.boden.gleich", gleich=ab["gleich"], gesamt=ab["gesamt"])
            + (texte.m("log.boden.abw", liste=ab["abweichend"][:3]) if ab["abweichend"] else "")
            + (texte.m("log.boden.fehlen", liste=ab["fehlen"][:3]) if ab["fehlen"] else ""))
        if ab["fehlen"] and "hd.json" in ab["fehlen"]:
            raise RuntimeError(texte.m("log.boden.hdjson"))
        if spiel is not None:
            ziel = spiel / "hd" / rz["id"]
            neu = ziel.with_name(ziel.name + ".neu")
            shutil.rmtree(neu, ignore_errors=True)
            shutil.copytree(paket, neu)
            alt_ = ziel.with_name(ziel.name + ".alt")
            shutil.rmtree(alt_, ignore_errors=True)
            if ziel.exists():
                os.replace(ziel, alt_)
            os.replace(neu, ziel)
            shutil.rmtree(alt_, ignore_errors=True)
            prot["ziel"] = str(ziel)
            log(texte.m("log.boden.ok", ziel=ziel))
        return {"status": "ok", "gleich": ab["gleich"], "gesamt": ab["gesamt"]}
    except (OSError, RuntimeError, ValueError, KeyError, TypeError) as e:
        prot.update(status="rueckfall", fehler=str(e)[:300])
        log(texte.m("log.boden.fehler", fehler=str(e)[:200]))
        return {"status": "rueckfall"}
    finally:
        bd.mkdir(parents=True, exist_ok=True)
        (bd / "boden.json").write_text(json.dumps(prot, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


STUFEN = {"entpacken": "stufe.entpacken", "pruefsummen": "stufe.pruefsummen", "originale": "stufe.originale", "grafiken": "stufe.grafiken",
          "einsetzen": "stufe.einsetzen", "fertig": "stufe.fertig"}


def set_lauf(a, wurzel: Path | None, w: Path, wahl: dict | None = None) -> int:
    """`--set-exportieren` / `--set-uebernehmen` (kern_rfr/fertigset.py). Exit 0 success, 2 aborted with a message (nothing
        changed), 3 installed but files damaged, packages rejected or no graphics set in the game (then no start file, no
        shortcuts)."""
    spiel = spiel_ordner(a.spiel)
    try:
        if spiel is None:
            raise fertigset.FertigsetFehler(texte.m("log.set.spiel"))
        if a.set_exportieren:
            s2 = a.s2 or bibliothek.config(wurzel).get("s2_pfad")
            if not s2:
                raise fertigset.FertigsetFehler(texte.m("log.set.s2.aus"))
            ids = [x for x in (a.set_pakete.split(",") if a.set_pakete else [a.paket, (boden_rezept() or {}).get("id")]) if x]
            rez = pfad_finden(R / layout.REZEPT / "erzeugen.rfr", R / "deploy" / "pakete" / a.paket / "erzeugen.rfr")
            fertigset.exportieren(spiel, Path(a.set_exportieren).expanduser(), ids, Path(s2).expanduser(),
                                  hashlib.sha256(rez.read_bytes()).hexdigest() if rez else "", log)
            return 0
        if not a.s2:
            raise fertigset.FertigsetFehler(texte.m("log.set.s2.ein"))
        if (gef := s2erkennung.wurzel_finden(Path(a.s2).expanduser())) is not None:
            spiel_bereit(gef, spiel)
        zehntel, t0 = [0], time.time()

        def fortschritt(anteil, stufe):   # console (setup.bat): one line every 10 % to show progress
            if int(anteil * 10) > zehntel[0]:
                zehntel[0] = int(anteil * 10)
                log(f"{zehntel[0] * 10} % ({texte.m(STUFEN[stufe]) if stufe in STUFEN else stufe}, {time.time() - t0:.0f} s)")
        b = fertigset.uebernehmen(Path(a.set_uebernehmen).expanduser(), spiel, Path(a.s2).expanduser(), w, _rttr_assets(a.rttr), log,
                                  fortschritt)
        log(texte.m("log.set.ok", status=wort(b["status"]), datei=w / "fertigset" / "uebernahme.json"))
        verknuepfen(spiel, wahl or {}, a.verknuepfungen is not None)
        return 0 if b["status"] == "ok" and spielkopie.grafikset(spiel) else 3
    except fertigset.FertigsetFehler as e:
        log(texte.m("log.set.abbruch", fehler=e))
        return 2


def main(argv: list[str] | None = None) -> int:
    with texte.sprache_gilt(texte.erkennen(texte.aus_argumenten(argv))) as sp:   # all output of the run, including the core
        return _main(argv, sp)


def _main(argv: list[str] | None, sp: str) -> int:

    def T(k):
        return texte.t(k, sp)

    ap = argparse.ArgumentParser(description=T("cli.sp.beschreibung"))
    ap.add_argument("--sprache", choices=texte.SPRACHEN, help=T("cli.sprache"))
    ap.add_argument("--s2", help=T("cli.sp.s2"))
    ap.add_argument("--nur", type=int, help=T("cli.sp.nur"))
    ap.add_argument("--bibliothek", help=T("cli.sp.bibliothek"))
    ap.add_argument("--set", default="auto", choices=["auto", "flux", "sdxl"], metavar=None if SDXL_ANGEBOTEN else "{auto,flux}",
                    help=T("cli.sp.set.sdxl" if SDXL_ANGEBOTEN else "cli.sp.set"))   # sdxl without SDXL_ANGEBOTEN: a note, see below
    ap.add_argument("--vram-ignorieren", action="store_true", help=T("cli.sp.vram-ignorieren"))
    ap.add_argument("--ram-ignorieren", action="store_true", help=T("cli.sp.ram-ignorieren"))
    ap.add_argument("--paket", default="rfr_flux", help=T("cli.sp.paket"))
    ap.add_argument("--rezept", help=T("cli.sp.rezept"))
    ap.add_argument("--promptdb", help=T("cli.sp.promptdb"))
    ap.add_argument("--backend", default="auto", choices=["auto", "rocm", "cuda", "cpu"])
    ap.add_argument("--rechner", default="computer")   # name in the measurement file, never the host name by itself
    ap.add_argument("--modelle-von", help=T("cli.sp.modelle-von"))
    ap.add_argument("--modell-quelle", help=T("cli.sp.modell-quelle"))
    ap.add_argument("--comfy-ordner", help=T("cli.sp.comfy-ordner"))
    ap.add_argument("--comfy-python", default="", help=T("cli.sp.comfy-python"))
    ap.add_argument("--comfy-url", help=T("cli.sp.comfy-url"))
    ap.add_argument("--nur-pruefen", action="store_true", help=T("cli.sp.nur-pruefen"))
    ap.add_argument("--ja", action="store_true", help=T("cli.sp.ja"))
    ap.add_argument("--nur-spiel", action="store_true", help=argparse.SUPPRESS)   # internal (test systems): only copy the original data
    ap.add_argument("--nur-winter", action="store_true", help=T("cli.sp.nur-winter"))
    ap.add_argument("--spiel", help=T("cli.sp.spiel"))
    ap.add_argument("--ziel", help=T("cli.sp.ziel"))
    ap.add_argument("--verknuepfungen", help=T("cli.sp.verknuepfungen"))
    ap.add_argument("--rttr", help=T("cli.sp.rttr"))
    ap.add_argument("--winter-probe", type=int, help=T("cli.sp.winter-probe"))
    ap.add_argument("--ohne-boden", action="store_true", help=T("cli.sp.ohne-boden"))
    ap.add_argument("--nur-boden", action="store_true", help=T("cli.sp.nur-boden"))
    ap.add_argument("--boden-probe", action="store_true", help=T("cli.sp.boden-probe"))
    ap.add_argument("--set-exportieren", metavar="ZIEL", help=T("cli.sp.set-exportieren"))
    ap.add_argument("--set-uebernehmen", metavar="QUELLE", help=T("cli.sp.set-uebernehmen"))
    ap.add_argument("--set-pakete", help=T("cli.sp.set-pakete"))
    ap.add_argument("--oberflaeche", action="store_true", help=T("cli.sp.oberflaeche"))
    ap.add_argument("--port", type=int, default=8767, help=T("cli.sp.port"))
    ap.add_argument("--lan", action="store_true", help=T("cli.sp.lan"))
    ap.add_argument("--browser", action="store_true", help=T("cli.sp.browser"))
    ap.add_argument("--aufraeumen", action="store_true", help=T("cli.sp.aufraeumen"))
    a = ap.parse_args(argv)
    bibliothek.utf8_ausgabe()
    layout.umziehen(R, Path(a.bibliothek).expanduser() if a.bibliothek else None, log)   # release extracted over an older layout
    bibliothek.spiel_verweis(R)
    if SDXL_ANGEBOTEN and a.set == "auto" and not (a.oberflaeche or a.nur_spiel or a.nur_winter or a.winter_probe or a.nur_boden or a.boden_probe
                                or a.set_exportieren or a.set_uebernehmen or a.comfy_url or a.comfy_ordner or a.aufraeumen):
        m = next(x for x in modelle.katalog()["modelle"].values() if x.get("standard"))
        sysinfo = basis.system_erfassen()
        # propose instead of aborting; on Windows FLUX stays, the SDXL path is Linux-only (umwandlung_windows)
        if os.name != "nt" and set_waehlen(sysinfo, m, a.backend, a.vram_ignorieren) == "sdxl":
            log(texte.t("sys.set.vorschlag", sp, name=m.get("name", ""), noetig=m.get("vram_gb"), gb=groesste_vram(sysinfo)))
            if not (a.ja or a.nur_pruefen) and basis.fragen(T("sys.set.frage"), T("log.set.ohne")).strip().lower() in ("n", "nein", "no"):
                raise SystemExit(vram_pruefen(sysinfo, m, a.backend, sp))
            a.set = "sdxl"
    if a.set == "sdxl":   # set "RfR SDXL" (proposed below the FLUX limit): own path (diffusers), own progress page
        if not SDXL_ANGEBOTEN:   # version 0.1: not shipped, a clear note instead of an import error
            raise SystemExit(T("sys.set.sdxl_spaeter"))
        if grund := umwandlung_windows(sp, sdxl=True):
            raise SystemExit(grund)
        log(texte.m("log.sdxl"))
        import setup_sdxl   # only here: not in the release of version 0.1
        return setup_sdxl.main(sdxl_argumente(a, spiel_ordner(a.spiel)))
    if a.oberflaeche:
        from kern_rfr import setup_ui
        args = [f"--{k.replace('_', '-')}={v}" for k, v in vars(a).items()
                if k in ("s2", "nur", "bibliothek", "paket", "rezept", "promptdb", "backend", "modelle_von", "modell_quelle", "comfy_ordner",
                         "comfy_python", "comfy_url", "port", "rttr", "spiel", "sprache", "ziel", "verknuepfungen") and v not in (None, "")]
        return setup_ui.main(args + [f"--{k}" for k in ("lan", "ohne-boden", "vram-ignorieren", "ram-ignorieren", "browser") if getattr(a, k.replace("-", "_"))])
    wurzel = Path(a.bibliothek).expanduser() if a.bibliothek else None
    zu_lang = bibliothek.pfad_zu_lang([a.bibliothek or str(bibliothek.wurzel()), a.spiel or ""], lang_aktiv=langpfade_aktiv())
    if zu_lang:
        raise SystemExit(zu_lang)
    bib = bibliothek.anlegen(wurzel)
    if a.aufraeumen:   # remove model, compute environment and intermediate files without asking
        aufraeumen(bib["wurzel"], next(x for x in modelle.katalog()["modelle"].values() if x.get("standard")), None)
        return 0
    # --ziel installs the release's game there (afterwards it counts as --spiel); shortcuts are then created by default,
    # without --ziel only with --verknuepfungen (otherwise tests and developers would clutter the menu).
    # They are created only once a graphics set is installed (verknuepfen)
    wahl = verknuepfungen_lesen(a.verknuepfungen if a.verknuepfungen is not None else ("beide" if a.ziel else "keine"))
    if a.ziel and not a.set_exportieren:
        try:
            a.spiel = installieren(Path(a.ziel).expanduser(), wurzel)["ziel"]
        except installation.InstallationsFehler as e:
            raise SystemExit(texte.m("inst.abbruch", fehler=e))
    if a.set_exportieren or a.set_uebernehmen:
        return set_lauf(a, wurzel, bib["wurzel"], wahl)
    w = bib["wurzel"]
    bibliothek.alte_bibliothek_uebernehmen(w / "assets", a.paket)
    rez = Path(a.rezept) if a.rezept else pfad_finden(R / layout.REZEPT / "erzeugen.rfr", R / "deploy" / "pakete" / a.paket / "erzeugen.rfr")
    db = Path(a.promptdb) if a.promptdb else pfad_finden(R / "promptdb" / "vorlagen.json", R / "deploy" / "promptdb" / "vorlagen.json")
    if not rez or not db:
        raise SystemExit(texte.m("log.rezept.fehlt"))
    db = db.parent if db.is_file() else db
    messung = basis.Messung(a.rechner, {"nur": a.nur, "rezept": hashlib.sha256(rez.read_bytes()).hexdigest()[:16], "kern": True})
    messung.privat[str(w)] = "<library>"

    def schritt(name, fn, *args):
        t0 = time.monotonic()
        try:
            erg = fn(*args)
        except BaseException:
            raise
        s = round(time.monotonic() - t0, 1)
        messung.daten["schritte"][name] = {"s": s, **({k: v for k, v in erg.items() if isinstance(v, (int, float, str, bool))}
                                                       if isinstance(erg, dict) else {})}
        messung.schreiben()
        log(f"{texte.m(SCHRITTE[name])}: {s} s")
        return erg

    comfy = None
    if a.nur_boden or a.boden_probe:   # the ground needs neither the game data nor a model (CC0 sources and code)
        bd = schritt("Boden", boden_lauf, w, spiel_ordner(a.spiel), a.boden_probe)
        return 0 if bd["status"] in ("ok", "probe") and bd.get("gleich", True) else 3
    try:
        # 1. Game data
        pfad = a.s2 or basis.fragen(texte.m("log.s2.frage"), texte.m("log.s2.ohne"))
        messung.privat[str(Path(pfad).expanduser())] = "<s2>"
        s2 = schritt("S2 erkennen", s2erkennung.einrichten, Path(pfad).expanduser(), wurzel)
        if s2["status"] == "keine":
            raise SystemExit(texte.m("log.s2.keine", grund=s2.get("grund", pfad)))
        log(texte.m("log.s2", pfad=s2["pfad"], status=wort(s2["status"]), n=sum(s2["extraktion"]["archive"].values())))
        if s2["extraktion"]["fehler"]:
            raise SystemExit(texte.m("log.s2.fehler", fehler="; ".join(s2["extraktion"]["fehler"][:3])))
        if not a.nur_pruefen:
            sb = schritt("Spiel", spiel_bereit, Path(s2["pfad"]), spiel_ordner(a.spiel))
            if a.nur_spiel:   # internal: copied only, playable once the graphics set is installed
                messung.lauf["status"] = "spiel"
                if sb["status"] != "ohne_spiel" and not spielkopie.grafikset(spiel_ordner(a.spiel)):
                    log(texte.m("log.ohne_grafik"))
                return 0 if sb["status"] != "ohne_spiel" else 3
        winter = winter_vorbereiten(a.paket, Path(s2["pfad"]), a.rttr)

        def originale(fehler):
            return texte.m("log.rez.fehlen", n=len(fehler), erster=fehler[0]) if fehler else texte.m("log.rez.passen")
        log(texte.m("log.rez.winter", n=len(winter["rezepte"]), zustand=originale(winter["fehler"])))
        sommer = sommer_vorbereiten(a.paket, Path(s2["pfad"]), a.rttr)
        if sommer["block"]:
            log(texte.m("log.rez.sommer", n=len(sommer["block"]["gebaeude"]), zustand=originale(sommer["fehler"])))
        paket_dir = w / "assets" / a.paket

        def ohne_modell():   # steps 7–9: summer, winter, installation
            sd = schritt("Sommer", sommer_lauf, sommer, paket_dir) if sommer["block"] else None
            wd = schritt("Winter", winter_lauf, winter, paket_dir, sommer)
            ed = schritt("Einsetzen", einsetzen, sommer, winter, paket_dir, spiel_ordner(a.spiel), a.paket,
                         rezept.lesen(rez.read_text(encoding="utf-8"))) \
                if sommer["block"] else None
            if not (a.ohne_boden or a.winter_probe):
                schritt("Boden", boden_lauf, w, spiel_ordner(a.spiel))
            return sd, wd, ed

        if a.nur_winter or a.winter_probe:
            if a.winter_probe and not a.bibliothek:
                raise SystemExit(texte.m("log.probe.bib"))
            if a.winter_probe:
                log(texte.m("log.probe.winter", n=winter_probe(winter, paket_dir, a.winter_probe, sommer)))
            sd, d, ed = ohne_modell()
            verknuepfen(spiel_ordner(a.spiel), wahl, a.verknuepfungen is not None)
            messung.lauf["status"] = "winter"
            n = min(a.winter_probe or 0, d["gesamt"])
            return 0 if not a.winter_probe or (d["ok"] >= n and (sd is None or (sd["ok"] >= n and ed["eintraege"] >= 2 * n))) else 3
        # 2. System (free space where the environment and the models go: in the library, not in the release folder)
        sysinfo = basis.system_erfassen(platz=w)
        k = modelle.katalog()
        m = next(x for x in k["modelle"].values() if x.get("standard"))
        backend, probleme, warnungen = system_bewerten(sysinfo, a.backend, m, sp, a.vram_ignorieren, a.ram_ignorieren)
        messung.daten["system"] = {**sysinfo, "backend": backend}
        if not (a.comfy_ordner or a.comfy_url):
            log(texte.m("log.platz.wofuer"))
        for x in warnungen:
            log(texte.m("log.warnung", text=x))
        if probleme and not a.comfy_ordner and not a.comfy_url:
            raise SystemExit("\n  ".join([texte.m("log.system"), *probleme]))
        # 3. Models
        lizenzen_bestaetigen(m, a.ja, a.nur_pruefen)
        suche = (Path(a.modelle_von).expanduser(),) if a.modelle_von else ()
        mdir = Path(a.comfy_ordner).expanduser() / "models" if a.comfy_ordner else w / "comfyui" / "models"
        fort = lambda n, i, g: log(f"  {n}: {i * 100 // g} %") if i % (256 << 20) < (1 << 20) else None  # noqa: E731
        if a.nur_pruefen:   # download nothing (otherwise a "check" would fetch 8.3 GB)
            erg = schritt("Modelle", lambda: modelle.pruefen(m, mdir, suche, w / "modelle-geprueft.json"))
            log(texte.m("log.modelle", liste=", ".join(f"{Path(n).name} {wort(s)}" for n, s in erg.items())))
            fehlt = sum(d["groesse"] for d in m["dateien"] if erg[d["datei"]] == "fehlt")
            log(texte.m("log.bereit", gb=fehlt / 2**30))
            messung.lauf["status"] = "geprueft"
            return 0
        erg = schritt("Modelle", lambda: modelle.beschaffen(m, mdir, suche, a.modell_quelle or "", fort, w / "modelle-geprueft.json"))
        log(texte.m("log.modelle", liste=", ".join(f"{Path(n).name} {wort(s)}" for n, s in erg.items())))
        # 4. ComfyUI
        if a.comfy_url:
            be = comfyui.ComfyUI(a.comfy_url)
            if not be.lebt():
                raise SystemExit(texte.m("log.comfy.url", url=a.comfy_url))
        else:
            ordner, py = (Path(a.comfy_ordner).expanduser(), a.comfy_python) if a.comfy_ordner else \
                schritt("ComfyUI einrichten", comfy_einrichten, w, backend, k, basis.windows_rocm(sysinfo))
            if not a.comfy_ordner:
                (ordner / "models").mkdir(exist_ok=True)
            comfy, be = schritt("ComfyUI starten", dienst_starten, ordner, py, w / "comfyui.log", 300, backend, groesste_vram(sysinfo, backend), w)
        # 5. Generate
        eintraege = rezept.lesen(rez.read_text(encoding="utf-8"))
        if a.nur:
            eintraege = eintraege[:a.nur]
        orig = Path(bibliothek.config(wurzel)["originale"])
        eintraege, rr = rttr_eingaenge(sommer, orig, eintraege)
        log(texte.m("log.rttr", n=rr["abgelegt"]) + (texte.m("log.rttr.ohne", n=rr["uebersprungen"]) if rr.get("uebersprungen") else ""))
        berichte = []
        t0 = time.monotonic()
        # 6. Package: written after every entry, a restart skips entries that passed
        p = {"ok": 0, "gesamt": 0}
        for i, e, b, p in umwandeln(eintraege, be, orig, db, w / "werkbank", w / "assets" / a.paket,
                                    hashlib.sha256(rez.read_bytes()).hexdigest(), a.nur, sp):
            berichte.append(b)
            gerechnet = [x for x in berichte if not x.get("uebersprungen")]
            rest = (time.monotonic() - t0) / max(len(gerechnet), 1) * (len(eintraege) - i - 1) if gerechnet else 0
            log(texte.m("log.eintrag", i=i + 1, n=len(eintraege), gebaeude=e["gebaeude"], zustand=ergebnis_text(b, sp), s=b["sekunden"], rest=rest / 60))
        messung.daten["schritte"]["Erzeugen"] = {"s": round(time.monotonic() - t0, 1), "eintraege": len(berichte),
                                                 "uebersprungen": sum(1 for b in berichte if b.get("uebersprungen")),
                                                 **zaehlen(berichte),
                                                 "sekunden_je_bild": [b["sekunden"] for b in berichte if not b.get("uebersprungen")]}
        log(f"{summe_text(p, sp)} {w / 'assets' / a.paket / 'paket.json'}")
        schritt("Ladebilder", ladebilder, a.paket, db, Path(s2["pfad"]), paket_dir, be, a.nur)
        # 7.–9. summer package, winter on top, installation into the game (no model, resumable like step 6)
        ohne_modell()
        verknuepfen(spiel_ordner(a.spiel), wahl, a.verknuepfungen is not None)   # only now: start file and shortcuts require graphics
        messung.lauf.update(status="fertig", ende=basis._jetzt())
        messung.daten["fertig"] = p["ok"] == p["gesamt"]
        messung.daten["gesamt_s"] = round(sum(s.get("s", 0) for s in messung.daten["schritte"].values()), 1)
        if comfy is not None:   # before cleaning up: ComfyUI runs from the environment that may be deleted
            comfyui.beenden(comfy)
            comfy = None
        if not a.comfy_ordner and not a.comfy_url:   # never touch a user-provided ComfyUI
            aufraeumen(w, m, sys.stdin is not None and sys.stdin.isatty())
        return 0 if p["ok"] == p["gesamt"] else 3
    except KeyboardInterrupt:
        messung.lauf.update(status="abgebrochen", ende=basis._jetzt())
        return 130
    except SystemExit as e:
        messung.lauf.update(status="fehler", ende=basis._jetzt(), grund=str(e)[:500])
        raise
    except (urllib.error.URLError, subprocess.CalledProcessError) as e:   # network gone, pip failed: one sentence instead of a traceback
        text = texte.t("sys.netz", sp, fehler=getattr(e, "reason", e)) if isinstance(e, urllib.error.URLError) else \
            texte.t("sys.hilfsprogramm", sp, programm=" ".join(Path(str(x)).name for x in e.cmd[:4]), code=e.returncode)
        messung.lauf.update(status="fehler", ende=basis._jetzt(), grund=text[:500])
        raise SystemExit(text) from None
    finally:
        if comfy is not None:
            comfyui.beenden(comfy)
        messung.schreiben()


def _sigterm(*_):
    raise KeyboardInterrupt


if __name__ == "__main__":
    # kill <pid> cleans up like Ctrl+C (stop ComfyUI, write the measurement file); a background run often ignores SIGINT
    signal.signal(signal.SIGTERM, _sigterm)
    sys.exit(main())
