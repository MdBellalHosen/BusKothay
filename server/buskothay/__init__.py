"""BusKothay server: crowdsourced live bus tracking for Dhaka.

The core algorithms (validation, route matching, rider fusion, arrival
estimates) are pure Python with no third-party dependencies, so they can be
tested and evaluated on any laptop. The web API in ``buskothay.api`` adds
FastAPI on top.
"""

__version__ = "0.1.0"
