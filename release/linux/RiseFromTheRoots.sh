#!/bin/bash
# Rise from the Roots, start script for Linux.
#
#   ./RiseFromTheRoots.sh                                   main menu
#   ./RiseFromTheRoots.sh SAVE/green-rivals.sav --autostart load a savegame directly (relative to userdata/.s25rttr)
#   ./RiseFromTheRoots.sh --pruefen                         only check whether the game can run on this system
#
# Settings, savegames, replays and logs are stored in userdata/.s25rttr next to this script. ~/.s25rttr (a regular
# Return to the Roots installation) is only read. A graphics set in hd/<id>/, the look package in look/ and the font in
# overlayfont/ are used if present.
set -euo pipefail

D="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
PROJ="$D/.."
UD="$D/userdata/.s25rttr"
mkdir -p "$UD/SAVE" "$UD/REPLAYS"

# First start: take over the settings of the regular installation (resolution, name, sound).
for f in CONFIG.INI IngameOptions.ini; do
    [[ -f "$UD/$f" || ! -f "$HOME/.s25rttr/$f" ]] || cp "$HOME/.s25rttr/$f" "$UD/"
done

# Import the supplied savegames and the savegames, replays, maps and addon presets of the regular installation.
# Files are copied, -u replaces only older ones.
shopt -s nullglob
for f in "$PROJ"/capture/savegames/*.sav "$HOME"/.s25rttr/SAVE/*.sav; do
    cp -u --reflink=auto "$f" "$UD/SAVE/"
done
for f in "$PROJ"/capture/replays/*.rpl "$HOME"/.s25rttr/REPLAYS/*.rpl; do
    cp -u --reflink=auto "$f" "$UD/REPLAYS/"
done
# The load dialog needs the map file for its preview, a savegame only stores the title of the map.
mkdir -p "$UD/MAPS" "$UD/WORLDS"
for f in "$HOME"/.s25rttr/MAPS/*.{swd,SWD,wld,WLD,lua}; do
    cp -u --reflink=auto "$f" "$UD/MAPS/"
done
for f in "$HOME"/.s25rttr/WORLDS/*.{swd,SWD,wld,WLD,lua}; do
    cp -u --reflink=auto "$f" "$UD/WORLDS/"
done
mkdir -p "$UD/PRESETS"
for f in "$HOME"/.s25rttr/PRESETS/*.ini; do
    cp -u --reflink=auto "$f" "$UD/PRESETS/"
done

# The game changes to its installation folder on startup, so file arguments are made absolute. Relative paths count from
# userdata/.s25rttr (e.g. SAVE/x.sav) or from the current folder.
args=()
for a in "$@"; do
    if [[ "$a" != -* && -e "$UD/$a" ]]; then a="$UD/$a"
    elif [[ "$a" != -* && -e "$a" ]]; then a="$(readlink -f "$a")"
    fi
    args+=("$a")
done

# Graphics sets (hd/<id>/hd.json, or a single one in hd/hd.json), unless the call names its own --hd.
hd=()
if [[ ( -f "$D/hd/hd.json" || -n "$(compgen -G "$D/hd/*/hd.json")" ) && " $* " != *" --hd"* ]]; then
    hd=(--hd "$D/hd")
    echo "HD graphics / HD-Grafiken: $D/hd"
fi

# Without a loadable graphics set (hd/ missing or unreadable) the game starts with the original graphics, without look and
# shaders. --hd is passed anyway, so the main menu can name the folder in its hint. With an explicit --hd a broken set
# ends the game with exit code 1.
ohne_hd=()
if [[ " $* " != *" --hd"* ]] && grep -qa "look-needs-hd" "$D/bin/s25client"; then
    ohne_hd=(--look-needs-hd)
    if [[ ${#hd[@]} -eq 0 ]]; then
        ohne_hd+=(--hd "$D/hd")
        echo "No graphics set in $D/hd, starting with the original graphics / Kein Grafikset, das Spiel startet mit der Originalgrafik"
    fi
fi

# Look package (light, water and terrain shaders), otherwise the built-in shaders.
look=()
if [[ -f "$D/look/look.json" && " $* " != *" --look"* ]]; then
    look=(--look "$D/look")
elif [[ " $* " != *" --look"* && " $* " != *" --shaders"* ]] && grep -qa "Shaders of the world (water" "$D/bin/s25client"; then
    look=(--shaders)
fi
if [[ ${#hd[@]} -gt 0 || ${#look[@]} -gt 0 ]]; then
    echo "Keys / Tasten: F5 new look on or off / neue Optik an oder aus, F6 console / Konsole"
fi

# Font for the texts above the buildings.
font=()
if [[ -f "$D/overlayfont/overlay_font.txt" && " $* " != *" --overlay-font"* ]]; then font=(--overlay-font "$D/overlayfont"); fi

export XDG_CACHE_HOME="${XDG_CACHE_HOME:-$HOME/.cache}"  # shader cache of Mesa stays in the real home folder
# Optional GLSL sources in glsl/ replace the built-in shaders.
[[ -d "$D/glsl" ]] && export RTTR_GLSL_DIR="$D/glsl"
export HOME="$D/userdata"
export LD_LIBRARY_PATH="$D/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
start=("$D/bin/s25client")
# >>> laufzeit
# The game is built on Fedora, other distributions have older or newer versions of glibc, Boost and SDL2. The supplied
# libraries are tried in this order, and the first set that loads the program and all drivers is used: as much of the
# system as possible, then libs/ (Boost, Lua ...), sdl/ (SDL2) and finally libc/ with its own loader.
if [[ -d "$D/libc" ]]; then
    lader="$D/libc/ld-linux-x86-64.so.2"
    vollstaendig() {  # $1 search path, $2 loader (empty: that of the system)
        local f aus
        for f in "$D"/bin/s25client "$D"/lib64/s25rttr/driver/*/*.so; do
            if [[ -n "$2" ]]; then aus="$("$2" --library-path "$1" --list "$f" 2>&1)" || return 1
            else aus="$(LD_LIBRARY_PATH="$1" ldd "$f" 2>&1)" || return 1; fi
            [[ "$aus" != *"not found"* ]] || return 1
        done
        if [[ -n "$2" ]]; then "$2" --library-path "$1" "$D/bin/s25client" --version >/dev/null 2>&1
        else LD_LIBRARY_PATH="$1" "$D/bin/s25client" --version >/dev/null 2>&1; fi
    }
    satz=""
    for s in "lib|" "lib:sdl|" "lib:libs|" "lib:libs:sdl|" "lib:libs:libc|$lader" "lib:libs:sdl:libc|$lader"; do
        pfad="$D/${s%|*}"; pfad="${pfad//:/:$D/}"
        if vollstaendig "$pfad" "${s#*|}"; then
            satz="${s%|*}"
            if [[ -n "${s#*|}" ]]; then start=("$lader" --library-path "$pfad" "$D/bin/s25client")
            else start=(env "LD_LIBRARY_PATH=$pfad" "$D/bin/s25client"); fi
            break
        fi
    done
    if [[ -z "$satz" ]]; then
        echo "Das Spiel startet auf diesem System nicht. Es fehlt: / The game does not start on this system. Missing:" >&2
        "$lader" --library-path "$D/lib:$D/libs:$D/sdl:$D/libc" --list "$D/bin/s25client" 2>&1 | grep -i "not found\|error" >&2 || true
        exit 1
    fi
fi
if [[ "${1:-}" == --pruefen ]]; then echo "OK ${satz:-system}"; exit 0; fi
# <<< laufzeit
# Memory limit: the game runs in its own systemd scope with MemoryMax, so a memory leak cannot affect the whole session.
# S2RTT_SPIEL_MEM sets the limit (0: no limit). Without systemd-run or a user manager the game starts directly.
# >>> speichergrenze
grenze=()
mem="${S2RTT_SPIEL_MEM:-8G}"
if [[ "$mem" != 0 ]] && command -v systemd-run >/dev/null 2>&1 \
    && systemd-run --user --scope --quiet --collect true >/dev/null 2>&1; then
    grenze=(systemd-run --user --scope --quiet --collect -p "MemoryMax=$mem" -p MemorySwapMax=2G --)
fi
# <<< speichergrenze
exec "${grenze[@]}" "${start[@]}" "${hd[@]}" "${ohne_hd[@]}" "${look[@]}" "${font[@]}" "${args[@]}" </dev/null
