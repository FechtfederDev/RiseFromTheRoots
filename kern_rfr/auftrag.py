"""Job and result of the core (data classes, JSON) and the "generate seeds, post-process, store" sequence.

Backend interface: `backend.erzeugen(auftrag, seed) -> PNG bytes` (raw image on magenta background). The sequence is
independent of the backend implementation."""
import json
import time
from dataclasses import asdict, dataclass, field
from io import BytesIO
from pathlib import Path

from PIL import Image

from . import nachbearbeitung

MAX_SEEDS = 6


@dataclass
class Auftrag:
    id: str
    gebaeude: str
    beschreibung: str
    prompt: str                      # final prompt (template + description), built by the caller
    vorlage: str
    seeds: list[int]
    eingang: str                     # path of the input image (original, RGBA)
    modell: str = "flux2klein"
    grund: tuple = (255, 0, 255)     # chroma key background of the input
    ebene: str = ""                  # path of an input layer (kern_rfr/vorlauf.py), applied to the model input only
    zeit: str = field(default_factory=lambda: time.strftime("%Y-%m-%dT%H:%M:%S"))

    def pruefen(self):
        if not self.id or any(c in self.id for c in "/\\") or self.id in (".", ".."):
            raise ValueError(f"Auftrags-Id {self.id!r} ungültig")
        if not 1 <= len(self.seeds) <= MAX_SEEDS:
            raise ValueError(f"1 bis {MAX_SEEDS} Seeds erlaubt")
        if len(set(self.seeds)) != len(self.seeds):
            raise ValueError("Seeds doppelt")

    def als_dict(self) -> dict:
        d = {**asdict(self), "grund": list(self.grund)}
        if not self.ebene:
            del d["ebene"]
        return d

    @classmethod
    def aus_dict(cls, d: dict) -> "Auftrag":
        d = dict(d)
        d["grund"] = tuple(d.get("grund", (255, 0, 255)))
        d["seeds"] = [int(s) for s in d["seeds"]]
        return cls(**d)


@dataclass
class Ergebnis:
    seed: int
    roh: str = ""                    # relative to the job folder
    nb: str = ""
    sekunden: float = 0.0
    info: dict = field(default_factory=dict)
    fehler: str = ""

    def als_dict(self) -> dict:
        return asdict(self)


def ordner(werkbank: Path, auftrag_id: str) -> Path:
    return Path(werkbank) / "jobs" / auftrag_id


def roh_datei(o: Path, seed: int) -> Path:
    return o / f"roh_s{seed}.png"


def nb_datei(o: Path, seed: int) -> Path:
    return o / f"nb_s{seed}.png"


def ausfuehren(a: Auftrag, backend, werkbank: Path, fortschritt=None) -> list[Ergebnis]:
    """Run all seeds of a job sequentially. Writes auftrag.json (job.json belongs to the UI), roh_s<seed>.png and
    nb_s<seed>.png per seed, and ergebnisse.json to <werkbank>/jobs/<id>/. A failing seed does not abort the others; the
    error is recorded in its result."""
    a.pruefen()
    o = ordner(werkbank, a.id)
    o.mkdir(parents=True, exist_ok=True)
    (o / "auftrag.json").write_text(json.dumps(a.als_dict(), indent=1, ensure_ascii=False), encoding="utf-8")
    original = Image.open(a.eingang).convert("RGBA")
    out: list[Ergebnis] = []
    for i, seed in enumerate(a.seeds):
        t0 = time.time()
        e = Ergebnis(seed=seed)
        try:
            roh = backend.erzeugen(a, seed)
            roh_datei(o, seed).write_bytes(roh)
            e.roh = roh_datei(o, seed).name
            nb, e.info = nachbearbeitung.bearbeiten(original, Image.open(BytesIO(roh)).convert("RGB"))
            nb.save(nb_datei(o, seed))
            e.nb = nb_datei(o, seed).name
        except Exception as ex:  # noqa: BLE001 – each seed independently
            e.fehler = f"{type(ex).__name__}: {ex}"[:500]
        e.sekunden = round(time.time() - t0, 1)
        out.append(e)
        (o / "ergebnisse.json").write_text(json.dumps([x.als_dict() for x in out], indent=1, ensure_ascii=False), encoding="utf-8")
        if fortschritt:
            fortschritt(i + 1, len(a.seeds), e)
    return out


def ergebnisse(werkbank: Path, auftrag_id: str) -> list[dict]:
    try:
        return json.loads((ordner(werkbank, auftrag_id) / "ergebnisse.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
