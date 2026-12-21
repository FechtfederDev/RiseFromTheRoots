"""Core library of the Rise from the Roots setup and asset converter.

Self-contained: depends only on the standard library, numpy and Pillow. All user-specific locations are resolved
by `bibliothek`."""

import os as _os
import sys as _sys

# On Windows, Pillow's font module _imagingft loads libfribidi-0.dll from PATH on import. An incompatible DLL from
# another application crashes python.exe (0xc000012f), and PIL.ImageDraw imports the module indirectly. The core never
# renders text, so the module is blocked; ImageFont handles the resulting ImportError itself.
if _os.name == "nt":
    _sys.modules.setdefault("PIL._imagingft", None)
