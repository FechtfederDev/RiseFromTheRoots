#!/usr/bin/env python3
"""Quick test for testers: checks the system, converts a few graphics through the regular setup and writes
`quicktest-result.txt` into the release folder.

    quicktest.bat            Windows with AMD or NVIDIA
    ./quicktest.sh           Linux with NVIDIA (or AMD)
    … [--nur 3] [--s2 FOLDER] [further setup options, e.g. --modelle-von FOLDER]

The file contains version, system, GPU, driver, peak VRAM, time per step and graphic, the check result per graphic and,
on errors, the end of the logs. It never contains the user name, host name, folders outside the release (`anonym`) or
images. The setup runs as a separate process with its own licence prompt; it works in the regular library, so a later
setup continues there."""
import argparse
import codecs
import getpass
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

HIER = Path(__file__).resolve().parent
R = HIER.parent
sys.path.insert(0, str(R))
from kern_rfr import bibliothek, nvidia, s2erkennung, texte  # noqa: E402
from kern_rfr.setup_ui import VORSCHLAEGE, VORSCHLAEGE_WIN  # noqa: E402

ERGEBNIS = R / "quicktest-result.txt"
PROTOKOLL_ZEILEN = 60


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


class VramSpitze(threading.Thread):
    """Polls the used video memory every second: value at start (desktop) and peak, in MiB."""

    def __init__(self, abfrage=nvidia.belegt_mib, takt: float = 1.0):
        super().__init__(daemon=True)
        self.abfrage, self.takt, self.start_mib, self.spitze_mib, self.ende = abfrage, takt, abfrage(), None, threading.Event()

    def run(self):
        while not self.ende.is_set():
            wert = self.abfrage()
            if wert is None:
                return
            self.spitze_mib = max(wert, self.spitze_mib or 0)
            self.ende.wait(self.takt)


def s2_vorschlag() -> str:
    for p in VORSCHLAEGE_WIN if os.name == "nt" else VORSCHLAEGE:
        try:
            if s2erkennung.wurzel_finden(str(Path(p).expanduser())) is not None:
                return str(Path(p).expanduser())
        except OSError:
            pass
    return ""


def _json(p: Path) -> dict:
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _ende(text: str, n: int = PROTOKOLL_ZEILEN) -> str:
    return "\n".join(re.sub(r"\x1b\[[0-9;]*m", "", text).splitlines()[-n:])   # without colour codes (ComfyUI)


def bericht(rc: int, dauer_s: float, messung: dict, paket: dict, vram: VramSpitze | None, ausgabe: str, comfy: str, version: dict,
            karten: list[dict]) -> str:
    """Text of the result file (not yet anonymised): short summary, then all data as JSON, then the logs."""
    s, schritte = messung.get("system", {}), messung.get("schritte", {})
    es = paket.get("eintraege", [])
    ok = sum(1 for e in es if e.get("innerhalb_toleranz"))
    zeilen = [f"Rise from the Roots quick test: {'PASSED' if rc == 0 and es and ok == len(es) else 'NOT PASSED'} (exit code {rc})",
              f"Version:   {version.get('release', '?')} ({version.get('source', '?')}) {version.get('plattform', '')}",
              f"System:    {s.get('distribution') or s.get('os', '?')}, {s.get('cpu', '?')}, {s.get('ram_gb', '?')} GB RAM",
              "GPU:       " + ("; ".join(f"{k['name']}, {k['vram_gb']} GB, driver {k['treiber']}, compute {k['rechenfaehigkeit']}" for k in karten)
                               or "; ".join(f"{g.get('name')}, {g.get('vram_gb')} GB{', driver ' + g['treiber'] if g.get('treiber') else ''}" for g in s.get("gpus", [])) or "none"),
              f"Backend:   {s.get('backend', '?')}",
              f"VRAM peak: {vram.spitze_mib} MiB (before start: {vram.start_mib} MiB)" if vram and vram.spitze_mib else "VRAM peak: not measured",
              f"Total:     {dauer_s / 60:.1f} min", "", "Steps:"]
    zeilen += [f"  {n}: {x.get('s')} s" for n, x in schritte.items()]
    zeilen += ["", f"Graphics ({ok} of {len(es)} accepted):"]
    zeilen += [f"  {e.get('gebaeude')}: {'ok' if e.get('innerhalb_toleranz') else 'REJECTED'}, "
               f"{'identical to the recipe' if e.get('pixel_gleich_rezept') else 'own pixels'}, {e.get('sekunden')} s"
               f"{', ' + str(e.get('fehler') or e.get('grund')) if e.get('fehler') or e.get('grund') else ''}" for e in es] or ["  none"]
    zeilen += ["", "--- data ---", json.dumps({"nvidia": karten, "messung": messung, "paket": paket}, indent=1, ensure_ascii=False),
               "", "--- end of the setup log ---", _ende(ausgabe)]
    if rc != 0 or ok != len(es):
        zeilen += ["", "--- end of the ComfyUI log ---", _ende(comfy)]
    return "\n".join(zeilen) + "\n"


def setup_laufen(befehl: list[str]) -> tuple[int, str]:
    """Starts the setup, shows and records its output. Input stays with the tester (licence prompt), hence per character."""
    p = subprocess.Popen(befehl, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env={**os.environ, "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1"})
    puffer, zeichen = b"", codecs.getincrementaldecoder("utf-8")("replace")   # a multi-byte character can span two reads
    try:
        while teil := os.read(p.stdout.fileno(), 4096):
            puffer += teil
            sys.stdout.write(zeichen.decode(teil))
            sys.stdout.flush()
        return p.wait(), puffer.decode("utf-8", "replace")
    except KeyboardInterrupt:   # Ctrl+C also reaches the setup, which cleans up itself
        return p.wait(), puffer.decode("utf-8", "replace")


def main(argv: list[str] | None = None) -> int:
    sp = texte.erkennen(texte.aus_argumenten(argv))
    t = lambda k, **w: texte.t(k, sp, **w)  # noqa: E731
    ap = argparse.ArgumentParser(description=t("kp.beschreibung"), epilog=t("kp.weitere"))
    ap.add_argument("--s2", help=t("cli.sp.s2"))
    ap.add_argument("--nur", type=int, default=3, help=t("cli.sp.nur"))
    ap.add_argument("--bibliothek", help=t("cli.sp.bibliothek"))
    ap.add_argument("--sprache", choices=texte.SPRACHEN, help=t("cli.sprache"))
    a, weiter = ap.parse_known_args(argv)
    bibliothek.utf8_ausgabe()
    print(t("kp.start", n=a.nur), flush=True)
    s2 = a.s2 or s2_vorschlag()
    if not s2:
        try:
            s2 = input(t("kp.s2")).strip().strip('"')
        except EOFError:
            raise SystemExit(t("kp.s2.fehlt"))
    w = Path(a.bibliothek).expanduser() if a.bibliothek else bibliothek.wurzel()
    paket = w / "assets" / "rfr_flux" / "paket.json"
    vorher = paket.stat().st_mtime if paket.is_file() else 0
    karten = nvidia.abfragen()
    vram = VramSpitze() if karten else None
    if vram:
        vram.start()
    beginn = time.time()
    rc, ausgabe = setup_laufen([sys.executable, str(HIER / "setup.py"), "--set", "flux", "--s2", s2, "--nur", str(a.nur), "--ohne-boden",
                                "--rechner", "quicktest", "--sprache", sp, *(["--bibliothek", a.bibliothek] if a.bibliothek else []), *weiter])
    if vram:
        vram.ende.set()
    messungen = sorted((R / "messungen").glob("messung-quicktest-*.json"), key=lambda p: p.stat().st_mtime)
    messung = _json(messungen[-1]) if messungen and messungen[-1].stat().st_mtime >= beginn - 2 else {}
    neu = paket.is_file() and paket.stat().st_mtime > vorher
    log = w / "comfyui.log"
    text = bericht(rc, time.time() - beginn, messung, _json(paket) if neu else {}, vram, ausgabe,
                   log.read_text(encoding="utf-8", errors="replace") if log.is_file() and log.stat().st_mtime >= beginn - 2 else "",
                   _json(R / "VERSION.json"), karten)
    ERGEBNIS.write_text(anonym(text, private_angaben(s2, w)), encoding="utf-8")
    print("\n" + t("kp.fertig", datei=ERGEBNIS), flush=True)
    return rc


if __name__ == "__main__":
    sys.exit(main())
