![Rise from the Roots, an HD mod for Return to the Roots](docs/images/logo.png)

# Rise from the Roots

[![Watch the trailer of Rise from the Roots](docs/images/video-trailer.jpg)](https://youtu.be/Fg3yckIPKwU)

*Rise from the Roots* is a graphics remaster for [Return to the Roots](https://github.com/Return-To-The-Roots/s25client),
the free open-source remake of *The Settlers II*. It gives the game a modern 2D look: detailed buildings, new ground,
water, lava and roads drawn by shaders, light and shadows, a new interface theme and map views. It keeps the
original game as it is:

- **Gameplay unchanged.** Game logic, synchronisation, savegames, replays and the network protocol are not touched.
  You can play online with and against players who use the unmodified Return to the Roots client of the same version.
- **Original look one key away.** F5 switches between the new and the original look at any time.
  F6 opens a console for fine tuning (`help` lists everything, `reset graphics` restores the defaults). Every graphic without a new version is drawn in the original.
- **No original graphics are distributed.** The new building graphics are derived from the original ones and therefore
  cannot be shipped. Instead the setup computes them on your own computer, from your own copy of the game, with a free
  image model and a recipe that is part of this repository.

**[About the project](docs/ABOUT.md)**: what is new, with pictures, how it was made, how to contribute and the roadmap.

## Status

Version 0.1 (December 2026) is the first public release. It is incomplete on purpose: buildings, ground, nature,
loading screens and the interface are done, settlers and animals still use the original sprites. Linux is the main
platform; on Windows the setup can import a finished graphics set or, as an experiment, convert on an AMD or NVIDIA card.
There is no macOS version yet, because there was no way to build and test one; contributions from the community are welcome.

## Installation

Download the package for Linux or Windows from the [releases page](https://github.com/FechtfederDev/RiseFromTheRoots/releases) and follow **[release/README.md](release/README.md)** (English and German): requirements,
the three setup steps, hardware measurements and known limits.

You need:

- *The Settlers II* **Gold Edition** (the folder with `DATA` and `GFX`, e.g. the GOG release). It is only read.
- For converting the graphics once: a graphics card with enough memory (see below) and some hours of computing time.
- For playing: a graphics card with OpenGL 3.3.

The converted graphics are required: Rise from the Roots starts only once the setup has installed them (or a finished set
from another of your computers). Without them only Return to the Roots starts, with an error message that the graphics are
missing. This is a design decision, not a technical limit: the new buildings, the self-made graphics, the effects and the
interface are made to match and should look like one piece.

### Install with an AI agent (experimental, Linux)

If you use Claude Code or another coding agent on your computer, give it this sentence:

```text
Here is the link to the repo: https://github.com/FechtfederDev/RiseFromTheRoots – clone it, read AGENTS.md and get the game running for me.
```

The agent follows **[AGENTS.md](AGENTS.md)**: it checks your computer, fetches the release package, asks for your copy of
*The Settlers II* and for your consent to licenses and large downloads, computes the graphics and tells you how to start.
New and little tested; NVIDIA cards are supported but not tried yet. The agent works on Linux only, the Windows package has its own setup.

## Graphics sets

The setup converts the graphics with FLUX.2-klein (Apache-2.0), a free model that is downloaded on your computer; the
results stay there. It needs a graphics card with 8 GB VRAM or more. With a smaller card, use a finished set converted
on another computer of yours (setup without conversion). A set for smaller cards is planned for a later version.

| Converting on | AMD | NVIDIA |
|---|---|---|
| Linux | tested (Radeon RX 9070 XT) | experimental, not tested |
| Windows | experimental, not tested (RX 5000 series or newer, Windows 11) | experimental, not tested (RTX 20 series or newer) |

"Not tested" means: the way is built in, but has not been tried on a real computer of that kind. The setup checks the card
before it converts and every graphic afterwards; `quicktest.bat` in the Windows package tries three graphics first. Reports are welcome.

Details, measured times and memory: [release/README.md](release/README.md). Ground textures and self-made graphics
(trees, fields, stones, symbols) come with the game and need no image model.

### Recipes and seeds

Every generated graphic has a recipe, so anyone can compute it again. `deploy/pakete/rfr_flux/erzeugen.rfr` is a text file
with one line per graphic. The line of the Roman barracks, shortened:

```
"gebaeude": "rom_z_255", "modell": "flux2klein", "vorlage": "flux2klein-key", "seed": 7,
"beschreibung": "roman barracks: wooden plank house with a palisade fence and a tall pole; ..."
```

The line also holds the post-processing, the checksum of the result and the target values of the quality check. If a graphic
fails the check on your computer, the game shows the original there.

| What | Where |
|---|---|
| Seed and recipe of every graphic | [`deploy/pakete/rfr_flux/erzeugen.rfr`](deploy/pakete/rfr_flux/erzeugen.rfr) |
| Descriptions of the buildings | [`deploy/promptdb/gebaeude/`](deploy/promptdb/gebaeude/) |
| Prompt templates and rules | [`deploy/promptdb/vorlagen.json`](deploy/promptdb/vorlagen.json) |
| Winter versions (snow added afterwards, without the image model) | [`deploy/pakete/rfr_flux/winter/`](deploy/pakete/rfr_flux/winter/) |

You can recompute single graphics with other seeds or descriptions in the Asset Converter (`RfR_AssetConverter.sh`, on
Windows `RfR_AssetConverter.bat`). [CONTRIBUTING.md](CONTRIBUTING.md) explains how to pass on a better result.

## Repository layout

| Path | Content |
|---|---|
| [`rttr/patches/`](rttr/patches/) | The game: a patch series on top of Return to the Roots at the commit in [`rttr/UPSTREAM`](rttr/UPSTREAM) |
| [`rttr/register.json`](rttr/register.json) | Snapshot of all switches of the mod (generated from the game) |
| [`kern_rfr/`](kern_rfr/) | Core of the setup and the asset converter (Python, numpy, Pillow) |
| [`release/`](release/) | Setup (command line and browser interface) and the player documentation |
| [`deploy/`](deploy/) | Recipes, prompt database |

How the parts fit together: **[ARCHITECTURE.md](ARCHITECTURE.md)**. Building the game from source:
**[BUILDING.md](BUILDING.md)**.

File names, identifiers and recipe fields of the Python code are partly in German, the comments are in English. The game code (the patch
series) is in English and follows the style of Return to the Roots.

## Legal notice

*The Settlers II* is not included and is required: the original game data (`DATA`, `GFX`) come from your own copy.
Graphics computed by the setup are derived from that copy; keep them on your own computers and do not pass them on.

*The Settlers* is a trademark of Ubisoft Entertainment. All other trademarks belong to their respective owners. This
project is not affiliated with or endorsed by Ubisoft, Blue Byte or the Return to the Roots team.

## License

Rise from the Roots is licensed under the **GNU General Public License v2.0 or later** (GPL-2.0-or-later), like
Return to the Roots. This covers the patch series, `kern_rfr/` and `release/`. The full text is in [LICENSE](LICENSE).

Third-party components (fonts, image models, libraries downloaded by the setup) keep their own licenses.
They are listed in [docs/LICENSES.md](docs/LICENSES.md) and, for files shipped with the release, in
[release/licenses/](release/licenses/).

Copyright (C) 2026 The Rise from the Roots authors.

## Thanks

To the **Return to the Roots** team (Settlers Freaks) for their work on the remake since 2005. Without
their engine, tools and careful code base this project would not exist. Thanks also to the Settlers II community.

---

## Deutsch

*Rise from the Roots* ist ein Grafik-Remaster für Return to the Roots, das freie Remake von *Die Siedler 2*. Das
Spiel selbst bleibt unverändert: gleiche Spiellogik, kompatible Spielstände und Replays, online spielbar mit und gegen
den Originalclient derselben Version. F5 schaltet jederzeit zwischen neuer und alter Optik um.

Die neuen Gebäudegrafiken werden nicht mitgeliefert, weil sie aus den Originalgrafiken abgeleitet sind. Das Setup
rechnet sie auf deinem Rechner aus deiner eigenen Kopie der *Siedler 2 Gold Edition* nach einem Rezept aus diesem
Repository, mit FLUX.2-klein (ab 8 GB Grafikspeicher). Ein Set für kleinere Karten ist für eine spätere Version geplant.
Erprobt ist die Umwandlung unter Linux mit AMD (Radeon RX 9070 XT). Linux mit NVIDIA sowie Windows mit AMD (ab RX 5000,
Windows 11) oder NVIDIA (ab der RTX-20-Reihe) sind eingebaut, aber experimentell und nicht erprobt.
Ohne diese umgewandelten Grafiken (oder ein fertiges Set von einem anderen eigenen Rechner) startet nur Return to the Roots
mit einer Fehlermeldung, dass die Grafiken fehlen. Das ist keine technische, sondern eine gestalterische Entscheidung: Neue
Gebäude, Eigenbau-Grafiken, Effekte und Oberfläche sind aufeinander abgestimmt und sollen aus einem Guss wirken.

Installation, Voraussetzungen und bekannte Grenzen: **[release/README.md](release/README.md)** (Deutsch und Englisch).
**Installation mit einem KI-Agenten (experimentell, Linux):** Mit Claude Code oder einem anderen Coding-Agenten auf deinem
Rechner genügt dieser Satz:

```text
Hier ist der Link zum Repo: https://github.com/FechtfederDev/RiseFromTheRoots – klone es, lies AGENTS.md und bring mir das Spiel zum Laufen.
```

Der Agent folgt der Anleitung **[AGENTS.md](AGENTS.md)** (Englisch), prüft den Rechner, fragt nach deiner Siedler-2-Kopie und
vor Lizenzen, großen Downloads und dem langen Lauf. Das ist neu und wenig erprobt, NVIDIA noch gar nicht. Der Agent
arbeitet nur unter Linux, das Windows-Paket hat ein eigenes Setup.

Lizenz: GPL-2.0-or-later wie Return to the Roots, Volltext in [LICENSE](LICENSE).
