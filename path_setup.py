"""
path_setup.py
=============
Import this module first so `monitoring`, `tools`, etc. resolve regardless of
the shell's current working directory (e.g. running from the parent folder).
"""

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent
_root = str(_PROJECT_ROOT)
if _root not in sys.path:
    sys.path.insert(0, _root)
