"""Training scripts for BusKothay's models."""

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
for _p in (_ROOT / "server", _ROOT):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
