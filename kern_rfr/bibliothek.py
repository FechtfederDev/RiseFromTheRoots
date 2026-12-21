"""Per-user library: the single location shared by setup, converter and game (config folder `rfr`).

Layout: <wurzel>/config.json, assets/<paket>/…, verlauf/, rezepte/, werkbank/ (converter jobs and results).
Root: environment variable RFR_BIBLIOTHEK, else per platform (Linux ~/.local/share/rfr, Windows %LOCALAPPDATA%\\rfr,
macOS ~/Library/Application Support/rfr). Pure path logic; nothing is created until `anlegen` is called."""
import json
import os
import sys
from pathlib import PurePath, Path, PurePosixPath, PureWindowsPath

from kern_rfr import texte

NAME = "rfr"
UNTERORDNER = ("assets", "verlauf", "rezepte", "werkbank", "modelle", "originale")
STANDARD_CONFIG = {"version": 1, "s2_pfad": "", "modellordner": "", "paketwurzel": "", "backend": "comfyui",
                   "sprache": "de", "lstpacker": "", "promptdb": "",
                   "originale": "", "modell_behalten": None}   # originale: folder with <name>.png input images (from S2 detection)
# Former package ids and their current ones (scheme rfr_<model>)
ALTE_PAKET_IDS = {"flux-exp": "rfr_flux"}


def standard_wurzel(plattform: str | None = None, umgebung: dict | None = None, home: str | None = None) -> PurePath:
    """Default folder per platform (`sys.platform` names). Parameters are for tests; without them the real environment is used."""
    p = plattform or sys.platform
    env = os.environ if umgebung is None else umgebung
    h = home if home is not None else os.path.expanduser("~")
    if p.startswith("win"):
        basis = env.get("LOCALAPPDATA") or PureWindowsPath(h, "AppData", "Local")
        return PureWindowsPath(basis, NAME)
    if p == "darwin":
        return PurePosixPath(h, "Library", "Application Support", NAME)
    basis = env.get("XDG_DATA_HOME") or PurePosixPath(h, ".local", "share")
    return PurePosixPath(basis, NAME)


PFAD_MAX_BASIS = 150   # Windows: 260 characters in total (MAX_PATH), of which up to about 100 are relative paths (images, catalogue, recipe)


def pfad_zu_lang(pfade: list[str], plattform: str | None = None, lang_aktiv: bool = False) -> str:
    """Message if, on Windows without `LongPathsEnabled` (`lang_aktiv`, read from the registry by `release/setup.py`), a
    target folder is longer than `PFAD_MAX_BASIS` characters; empty otherwise. Without this check the setup fails midway
    with `FileNotFoundError` in `mkdir`."""
    if not (plattform or sys.platform).startswith("win"):
        return ""
    if lang_aktiv:
        return ""
    zu_lang = [p for p in pfade if p and len(os.path.abspath(p)) > PFAD_MAX_BASIS]
    if not zu_lang:
        return ""
    return texte.m("grund.pfad.lang", n=len(os.path.abspath(zu_lang[0])), max=PFAD_MAX_BASIS, pfad=zu_lang[0])


def wurzel(umgebung: dict | None = None) -> Path:
    """Library root: RFR_BIBLIOTHEK takes precedence over the default folder."""
    env = os.environ if umgebung is None else umgebung
    if env.get("RFR_BIBLIOTHEK"):
        return Path(env["RFR_BIBLIOTHEK"]).expanduser()
    return Path(standard_wurzel(umgebung=env))


def pfade(w: Path | None = None) -> dict[str, Path]:
    w = Path(w) if w is not None else wurzel()
    return {"wurzel": w, "config": w / "config.json", **{u: w / u for u in UNTERORDNER}}


def anlegen(w: Path | None = None) -> dict[str, Path]:
    """Create folders and config.json (existing ones are left untouched)."""
    p = pfade(w)
    for u in UNTERORDNER:
        p[u].mkdir(parents=True, exist_ok=True)
    if not p["config"].exists():
        p["config"].write_text(json.dumps(STANDARD_CONFIG, indent=1, ensure_ascii=False), encoding="utf-8")
    return p


def config(w: Path | None = None) -> dict:
    """config.json with defaults for missing fields; an unreadable file counts as empty."""
    try:
        c = json.loads(pfade(w)["config"].read_text(encoding="utf-8"))
    except (OSError, ValueError):
        c = {}
    c = {**STANDARD_CONFIG, **(c if isinstance(c, dict) else {})}
    if c.get("paket") in ALTE_PAKET_IDS:
        c["paket"] = ALTE_PAKET_IDS[c["paket"]]
    return c


def config_setzen(werte: dict, w: Path | None = None) -> dict:
    p = anlegen(w)
    c = {**config(w), **werte}
    p["config"].write_text(json.dumps(c, indent=1, ensure_ascii=False), encoding="utf-8")
    return c


def alte_bibliothek_uebernehmen(assets: Path, paket_id: str) -> str | None:
    """Continue the work in `<assets>/<old id>` under the new id `paket_id` (rename it while `<assets>/<paket_id>`
    does not exist yet), so graphics that already passed stay passed. Returns the old id taken over, or None."""
    for alt, neu in ALTE_PAKET_IDS.items():
        if neu == paket_id and (Path(assets) / alt).is_dir() and not (Path(assets) / neu).exists():
            os.replace(Path(assets) / alt, Path(assets) / neu)
            return alt
    return None


def paket_ordner(paket: str, w: Path | None = None) -> Path:
    """assets/<paket>; the package id must not be a path (letters, digits, - _ . only)."""
    if not paket or paket in (".", "..") or any(not (c.isalnum() or c in "-_.") for c in paket):
        raise ValueError(f"Paket-Id {paket!r} ungültig")
    return pfade(w)["assets"] / paket


def utf8_ausgabe() -> bool:
    """Redirected output (file, pipe) on Windows otherwise uses cp1252, which garbles non-ASCII text for UTF-8 readers.
    Switches stdout/stderr to UTF-8 (replacing unencodable characters); a console (tty) is left alone since Python
    writes to it through the Unicode API. Returns True if anything was switched."""
    geaendert = False
    for strom in (sys.stdout, sys.stderr):
        kodierung = (getattr(strom, "encoding", None) or "").lower().replace("-", "").replace("_", "")
        if kodierung != "utf8" and hasattr(strom, "reconfigure") and not strom.isatty():
            strom.reconfigure(encoding="utf-8", errors="replace")
            geaendert = True
    return geaendert


def spiel_verweis(wurzel: Path, plattform: str | None = None) -> str:
    """Link `build/rttr` -> `../game` (layout.SPIEL) in the release folder, expected by the bundled tooling (RTTR_BUILD).
    The release archive does not contain it (dangling Linux symlinks break scp and Windows extractors), so it is created
    at start: a directory junction on Windows (no admin rights needed), else a symlink. A link left by an earlier
    layout (to `../spiel`) is replaced.
    Returns "vorhanden", "angelegt", "kein-spiel" (no game folder in the release) or "fehlgeschlagen" (never raises)."""
    import subprocess
    from kern_rfr import layout
    spiel, link = wurzel / layout.SPIEL, wurzel / "build" / "rttr"
    ist_link = link.is_symlink() or (hasattr(link, "is_junction") and link.is_junction())
    try:
        if ist_link and os.path.basename(os.readlink(link).rstrip("/\\")) == layout.SPIEL:
            return "vorhanden"
    except OSError:
        pass
    if link.exists() and not ist_link:
        return "vorhanden"
    if not spiel.is_dir():
        return "kein-spiel"
    try:
        if ist_link:
            link.unlink() if link.is_symlink() else os.rmdir(link)
        link.parent.mkdir(parents=True, exist_ok=True)
        if (plattform or os.name) == "nt":
            r = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(spiel)], capture_output=True)
            return "angelegt" if r.returncode == 0 else "fehlgeschlagen"
        link.symlink_to(Path("..") / layout.SPIEL)
        return "angelegt"
    except OSError:
        return "fehlgeschlagen"
