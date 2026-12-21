# Installing Rise from the Roots with an AI agent

For coding agents (Claude Code and others) whose human says something like: *"Here is the link to the repo, get the game
running for me."* **Experimental, Linux only (x86_64).** Background for humans: [README.md](README.md) and
[release/README.md](release/README.md).

The release package contains the game. The new building graphics are not included: a setup computes them on this computer
from the human's own copy of *The Settlers II* with a free image model. You do it without any window, on the command line.
**Rise from the Roots needs these graphics.** It can only be played once they are installed (end of step 6, or a finished
set imported from another computer). Without them only Return to the Roots starts, with an error message that the graphics
are missing. This is a design decision, not a technical limit: the new buildings, the self-made graphics, the effects and the
interface are made to match and should look like one piece. Do not offer the human to play before that, and do not suggest
skipping the conversion or working around it.

## Rules

1. **Original game data:** only from the human's own copy of *The Settlers II* Gold Edition. Look for it or ask. Never
   download it, never change it, never upload it or pass it on. The same goes for the graphics the setup generates.
2. **Licenses are accepted by the human, not by you.** Show the model license from step 3 and ask. Use `--ja` ("yes to all
   prompts") only after the human has clearly agreed.
3. **Ask before** anything with `sudo`, system packages, drivers, downloads of several GB and the run of several hours. Name
   the size and the time honestly; use the numbers in this file and say on which device they were measured.
4. **Stay inside** the game folder you create and the setup's data folder (`~/.local/share/rfr`). Do not delete or change
   anything else.
5. **Do not bypass checks** of the setup (`--vram-ignorieren`, edited scripts, other model versions) without asking.
6. **Windows:** these steps are for Linux only. The Windows package has its own setup window: it imports a finished set from
   another computer of the same person, or converts on an AMD card (RX 5000 series or newer) or an NVIDIA card (both
   experimental, not tried on a real Windows computer yet; Intel does not work there). Point the human to [release/README.md](release/README.md), "Windows", and stop, do not improvise.
   macOS: not supported.

The setup speaks English and German. Put `export RFR_SPRACHE=en` before the calls, the messages are quoted here in English. The
names of the options are German and explained where you need them.

## Step 1: Check the computer

```bash
uname -sm                                   # Linux x86_64
python3 --version                           # 3.10 to 3.14
free -g | head -2                           # total 10 GB or more
df -h "$HOME"                               # 45 GB free or more
for d in /sys/class/drm/card[0-9]/device; do echo "$d $(cat $d/vendor) $(cat $d/mem_info_vram_total 2>/dev/null)"; done
ls -l /dev/kfd /dev/dri                     # both are devices of the graphics driver
test -r /dev/kfd -a -w /dev/kfd && echo "AMD compute device ok"
nvidia-smi --query-gpu=name,memory.total --format=csv    # only with an NVIDIA card
python3 -c "import venv, ensurepip" && echo "venv ok"
echo "session: ${WAYLAND_DISPLAY:-}${DISPLAY:-}"         # empty: no desktop session in this shell
```

Vendor `0x1002` is AMD (the number behind it is the graphics memory in bytes), `0x10de` NVIDIA, `0x8086` Intel.

| What you find | What it means |
|---|---|
| AMD, 8 GB or more, `/dev/kfd` ok | FLUX.2-klein on the graphics card (recommended). Measured only on a Radeon RX 9070 XT. No ROCm installation needed, the setup downloads its own PyTorch. Old cards may not be supported by it; step 5 shows that. |
| NVIDIA, 8 GB or more, `nvidia-smi` works | FLUX.2-klein with CUDA (recommended). Supported by the setup, **not tested yet**. Needs the proprietary driver, not the CUDA toolkit. |
| 8 to 12 GB | Works in measurements with a memory limit, never tried on a real 8 GB card. Tell the human. |
| Less than 8 GB, Intel, or no graphics card | No practical conversion: the setup stops with a note (only `--backend cpu` would compute on the processor, not measured; expect days). The way to go: import a finished set from another computer of the same person (`--set-uebernehmen`, see [release/README.md](release/README.md)). Without converted graphics the game does not start (only Return to the Roots with an error message), so there is no "play without them". |

**Ask for `sudo` only once.** Collect everything from this step that needs it (the package for `venv`, the group `render`, missing
libraries of the desktop), then show the human the complete commands and what each one is for, in one question.

Problems:
- No `venv ok`: the setup cannot create its Python environments. Debian and Ubuntu: package `python3-venv`.
- AMD card in the list, but `/dev/kfd` is missing altogether (no question of rights): the computing part of the driver `amdgpu` is
  not there. Usual reasons: you are in a container or virtual machine without access to the card (`systemd-detect-virt` names it),
  or the kernel driver is not loaded (`lsmod | grep amdgpu`). The setup would then compute on the processor, for days. Stop
  before step 5 and tell the human what is missing; importing a finished set is the other way. Do not change the driver yourself.
- `/dev/dri` is missing: no graphics card is available for drawing either. The game then draws on the processor, far too slowly for
  playing. You can install everything, but the human has to play on a system with a working graphics driver.
- No desktop session (SSH, container, text console): everything up to step 6 works, only starting the game does not. The human starts
  it later in the desktop of that computer; the game does not run over plain SSH.
- `/dev/kfd` exists but is not writable: the user usually has to be in the group `render` (`ls -l /dev/kfd` shows it). Changing
  groups needs `sudo` and a new login: ask.
- NVIDIA card but no `nvidia-smi`: the proprietary driver is missing. Installing a driver is the human's decision.
- Python newer than 3.14: install an older one next to it (ask) and put `RFR_PYTHON=/path/to/python3.14` in front of every
  `./setup.sh`.
- Home partition too small: put the data folder elsewhere with `export RFR_BIBLIOTHEK=/big/disk/rfr` before **every** call.
  The setup itself only checks the free space of the game folder.

## Step 2: Get the release package

First look whether the human already has it: `RiseFromTheRoots-*-linux.tar.gz` next to this repository or in the download
folder. If not, list the releases of the repository you were given. Without a remote on GitHub (ZIP download, copied folder) the
lines use the public repository of the project:

```bash
url=$(git remote get-url origin 2>/dev/null)                       # run inside this repository
case "$url" in
  *github.com*) slug=$(echo "$url" | sed -E 's#^.*github\.com[:/]##; s#\.git$##') ;;
  *) slug=FechtfederDev/RiseFromTheRoots ;;
esac
curl -fsSL "https://api.github.com/repos/$slug/releases" | python3 -c '
import json, sys
for r in json.load(sys.stdin):
    for a in r["assets"]:
        print(r["tag_name"], a["size"] // 2**20, "MB", a["browser_download_url"])'
```

Take the newest archive with `linux` in its name and the file `SHA256SUMS` of the same release. Put both into a new, empty
folder (ask where). Do not use the folder of this repository, it is often called `RiseFromTheRoots` already. Check and unpack:

```bash
mkdir -p ~/Games/rise-from-the-roots && cd ~/Games/rise-from-the-roots
curl -fLO "<url of the linux archive>" && curl -fLO "<url of SHA256SUMS>"
sha256sum -c --ignore-missing SHA256SUMS         # <archive>: OK
tar -xzf RiseFromTheRoots-*-linux.tar.gz && cd RiseFromTheRoots-*/ && ls setup.sh game/RiseFromTheRoots.sh
```

Checksum does not match: delete the archive, download it once more, then stop and tell the human. No release or no Linux
archive there: build from source, see the end of this file.

All following commands run in this unpacked folder.

## Step 3: Find The Settlers II and check everything

You need the folder that contains `DATA` and `GFX`. Ask the human where the game is, or search (reads only):

```bash
find "$HOME" /mnt /media /run -maxdepth 8 -type d -iname gfx 2>/dev/null | while read -r g; do
  p=$(dirname "$g"); ls -d "$p"/[Dd][Aa][Tt][Aa] >/dev/null 2>&1 && echo "$p"; done
```

Found nothing: ask the human to install or copy their own game. If they have no copy, the installation ends here (it is sold
for example at GOG). Then:

```bash
export RFR_SPRACHE=en
S2="/path/to/the/folder/with/DATA/and/GFX"
./setup.sh --nur-pruefen --s2 "$S2"              # check: loads no model, accepts no license, does not touch the game
```

This check does write two things: if numpy or Pillow are missing, the first call installs them into a new folder `.venv-kern` inside
the game folder (about 100 MB from PyPI), and it unpacks the old graphics of the human's copy into the data folder of rule 4.
Expected: exit code 0 and

```text
[setup] S2: <folder> (recognised), 3098 graphics
[setup] FLUX.2-klein-4B (GGUF Q8_0): license Apache-2.0, 3 files, 8.3 GB     (followed by the license text and links)
[setup] S2 and system ready (only checked), download during the setup: 8.3 GB.
```

- `(partly recognised)` or `(unknown edition)` instead of `(recognised)`: another edition. Tell the human that single graphics may
  stay original. `S2 installation not found`: wrong folder.
- `WARNING …`: read it to the human (card between 8 and 12 GB, NVIDIA not tested yet, memory of the card not readable).
- `WARNING no suitable graphics card: conversion on the processor, this takes very long`: **do not go on to step 5**, it would take
  days. Find out why with step 1 (`/dev/kfd`, `nvidia-smi`), or stay with the last row of its table.
- `System not ready: …`: the reasons follow (RAM, free space, Python). Solve them with the human, do not work around them.
- `Python with numpy and Pillow needed`: the module `venv` is missing, see step 1.
- `… needs a graphics card with at least 8 GB …`: the card is too small for the conversion, see the last row of the table in
  step 1 (finished set from another computer).

## Step 4: Check that the game will start here

```bash
game/RiseFromTheRoots.sh --pruefen              # last line: OK lib (or another name)
```

`Es fehlt: / … Missing:` names missing libraries of the desktop (OpenGL, X11). This only checks the libraries; the game is **not
ready to play yet**. The setup copies DATA and GFX into the game folder by itself in step 5 (a copy, the source stays), the
graphics follow in step 6. Do not start the game now and do not offer it to the human: without the converted graphics only
Return to the Roots starts, with an error message. `Could not get username` at the start: the variable `USER` is not set (only
in containers and minimal shells), `export USER="$(id -un)"` helps.

## Step 5: Ask, then compute three graphics as a trial

Ask the human for a clear yes to all of this:
- the model license from step 3 (Apache-2.0; model files 8.3 GB),
- the download: about 15 GB altogether (models, PyTorch, ComfyUI; measured with AMD) and about 45 GB of disk space,
- the time of the full run in step 6: about 2 hours on a Radeon RX 9070 XT with a Ryzen 7 5800X, one of them on the processor
  only. Other cards are not measured. The graphics card is busy meanwhile, games will stutter.

Then start the trial in the background, so that a time limit of your tools does not stop it:

```bash
nohup ./setup.sh --s2 "$S2" --ja --nur 3 --ohne-boden > trial.log 2>&1 < /dev/null &
echo $! > setup.pid
kill -0 "$(cat setup.pid)" 2>/dev/null && echo running || echo finished
tail -n 5 trial.log
```

The download depends on the connection; after it, one picture takes about 18 seconds on the RX 9070 XT (the first one up to
45). Good result:

```text
[setup] [1/3] afr_z_250: ok, identical pixels (… s, about … min left)         (or: ok, within tolerance)
[setup] Conversion: 3 of 3 graphics accepted, …
[setup] Installed: … entries … into …/game/hd/rfr_flux
```

- `ok, within tolerance`: normal on other hardware than ours, which calculates slightly differently.
- `rejected, the original stays there: …`: the picture did not pass the check of the recipe. If this happens to all three, **do
  not start the full run**. Suggest a newer graphics driver (the human decides), repeat the trial once, then report card, driver
  and the reasons from `trial.log` to the human; they may open an issue.
- `error, the original stays there: …`: look at the reason and at `comfyui.log`.
- `CUDA out of memory`, `HIP out of memory` in `comfyui.log`: close other programs that use the graphics card, try once more.
  `comfyui.log` is in the data folder (`~/.local/share/rfr`).
- `ComfyUI quit by itself`: the reason is at the end of `comfyui.log`. A message about an unsupported GPU means that PyTorch does
  not know this card; then only the options of the last table row in step 1 remain.
- Download broke off: start the same command again, finished files are kept.

Compute the expected time of the full run from the seconds in `trial.log`: 239 pictures times the seconds per picture, plus 21
loading screens and about one hour for the ground (processor). Tell the human and ask whether to go on now.

## Step 6: The full run

```bash
nohup ./setup.sh --s2 "$S2" --ja > setup.log 2>&1 < /dev/null &
echo $! > setup.pid
tail -n 3 setup.log                              # look now and then, not every minute
```

- **Interrupted** (computer off, crash, you stopped it): the same command again continues, finished pictures are skipped
  (`already done`).
- **Stop on purpose:** `kill "$(cat setup.pid)"`. The setup then also ends ComfyUI. Only this process, no `pkill`.
- The computer must not go to sleep meanwhile. Ask the human to switch that off for the time.
- `Conversion stopped: none of the first 5 graphics passed the check …`: the setup gives up by itself, see step 5.
- **Done** when the process has ended and the log shows `Conversion: N of M graphics accepted` and `Ground: installed into …`. Rejected pictures stay original; that is fine for a few.

## Step 7: Start and report

The setup has already installed everything into `game/hd/`. Only when `setup.log` shows `Play: …/game/RiseFromTheRoots.sh` are the
graphics in the game. Then let the human start `game/RiseFromTheRoots.sh` in their desktop session (or start it there for them if they
want; it needs a graphical session). `No graphics set in the game yet` instead: no graphic passed, the game would only show the
error message; go back to the problems of step 5 instead of starting it.
F5 switches between the new and the original look.

Tell the human at the end: where the game folder and the data folder are and how big they are (`du -sh`), how many graphics
passed, how long it took, and how to remove everything (delete the game folder and the data folder; savegames are in
`game/userdata/`). The timing file in `messungen/` contains hardware data and times, no graphics; only the human decides
whether to send it to the project.

## No release package: build from source

More work and without the self-made graphics (trees, fields, stones), they are only in the package.

1. Build the game as described in [BUILDING.md](BUILDING.md) (tested on Fedora 44). Ask before installing the packages. Use `-j3`
   with 8 GB RAM. Result: `s25client/build/bin/s25client` next to this repository.
2. In this repository, prepare Python and copy the game data into the build:

   ```bash
   python3 -m venv .venv && .venv/bin/pip install numpy pillow
   B="$(realpath ../s25client/build)"; S2="/path/to/the/folder/with/DATA/and/GFX"
   .venv/bin/python -c 'import sys; from pathlib import Path; from kern_rfr import spiel; print(spiel.s2_einsetzen(Path(sys.argv[1]), Path(sys.argv[2])))' "$S2" "$B"
   ```
3. Steps 3, 5 and 6 with this command instead of `./setup.sh`:

   ```bash
   .venv/bin/python release/setup.py --spiel "$B" --rttr "$B/share/s25rttr/RTTR/assets" --s2 "$S2" --nur-pruefen
   ```
4. Start after step 6 (with the graphics): `"$B/bin/s25client" --hd "$B/hd" --shaders`
