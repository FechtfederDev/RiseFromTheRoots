#!/usr/bin/env bash
# Rise from the Roots - Asset Converter (Linux).
# Without arguments (or by double click) the page opens in a window of its own and the converter ends with it.
# With options it only prints the address, e.g. ./RfR_AssetConverter.sh --s2 ~/Games/S2 --lan (--help lists them).
# Requires Python 3.10+ with numpy and Pillow. The converter starts and stops ComfyUI (FLUX.2 klein) from the setup's
# environment on demand (kern_rfr/backend/dienst.py); set RFR_COMFY_URL to use an existing instance instead.
set -eu
hier="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
py="${RFR_PYTHON:-python3}"
# Fall back to the venv created by setup.sh if the system Python lacks numpy or Pillow.
if ! "$py" -c 'import numpy, PIL' 2>/dev/null && [ -x "$hier/.venv-kern/bin/python" ]; then py="$hier/.venv-kern/bin/python"; fi
if ! "$py" -c 'import numpy, PIL' 2>/dev/null; then
  text="Python with numpy and Pillow needed: run ./setup.sh once, or set RFR_PYTHON=/path/to/python.
Python mit numpy und Pillow nötig: einmal ./setup.sh ausführen oder RFR_PYTHON=/pfad/zu/python setzen."
  echo "$text" >&2
  # Started by double click there is no terminal: show the message in a dialog.
  if [ ! -t 2 ] && [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]; then
    kdialog --error "$text" 2>/dev/null || zenity --error --text="$text" 2>/dev/null || notify-send "Asset Converter" "$text" 2>/dev/null || true
  fi
  exit 1
fi
args=("$@")
[ $# -gt 0 ] || args=(--browser)
# Use the bundled prompt database unless --promptdb is given explicitly.
case " $* " in
  *" --promptdb "*) ;;
  *) if [ -f "$hier/promptdb/vorlagen.json" ]; then args+=(--promptdb "$hier/promptdb")
     elif [ -f "$hier/deploy/promptdb/vorlagen.json" ]; then args+=(--promptdb "$hier/deploy/promptdb"); fi ;;
esac
cd "$hier"
exec "$py" -m kern_rfr.converter "${args[@]}"
