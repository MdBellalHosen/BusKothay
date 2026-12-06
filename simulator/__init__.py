"""Trip simulator and offline evaluation for BusKothay.

Lets the whole server pipeline run and be measured with zero real users:
synthetic buses drive the sample routes, synthetic riders' phones send noisy
GPS pings, and fake devices try to break things.
"""

import sys
from pathlib import Path

_SERVER = Path(__file__).resolve().parents[1] / "server"
if str(_SERVER) not in sys.path:
    sys.path.insert(0, str(_SERVER))
