"""Tunable parameters and server settings.

Algorithm parameters live in :class:`Params` so the simulator and tests can
try different values; the numbers below are starting points from the PRD,
to be tuned on recorded trips.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class ValidationParams:
    # Bangladesh bounding box; pings outside it are rejected.
    min_lat: float = 20.5
    max_lat: float = 26.7
    min_lon: float = 88.0
    max_lon: float = 92.7
    max_accuracy_m: float = 75.0
    max_reported_speed_mps: float = 33.0  # ~120 km/h
    max_implied_speed_mps: float = 40.0  # jump detector between two pings
    min_interval_s: float = 1.0  # per device
    max_future_s: float = 30.0
    max_age_s: float = 300.0
    jump_reset_count: int = 3  # this many consistent "jumps" = genuine relocation


@dataclass
class MatchingParams:
    gps_sigma_m: float = 20.0  # floor for GPS noise
    max_offset_m: float = 100.0  # farther than this from every route = off network
    emission_cap_m: float = 200.0  # skip exact projection for routes this far away
    outlier_cost: float = 2.0  # most one fix can count against a route (log-odds)
    outlier_sigmas: float = 2.5  # fixes farther than this many sigmas skip direction fitting
    max_bus_speed_mps: float = 25.0
    window_margin_m: float = 150.0
    confirm_probability: float = 0.95  # above what one outlier alone can cause
    keep_probability: float = 0.6  # once confirmed, stay confirmed above this
    confirm_streak: int = 3  # fixes in a row the leader must hold
    min_pings_to_confirm: int = 3
    min_progress_m: float = 100.0  # movement along the route needed to know the direction
    candidate_probability: float = 0.25
    off_network_pings: int = 3
    trip_gap_s: float = 120.0  # silence longer than this starts a new trip
    hint_log_prior: float = 8.0  # weight of "I am on bus X" (log-odds), see matching.py


@dataclass
class FusionParams:
    join_distance_m: float = 50.0
    leave_distance_m: float = 120.0
    join_speed_diff_mps: float = 4.0
    merge_distance_m: float = 40.0
    merge_speed_diff_mps: float = 3.0
    merge_after_s: float = 60.0
    member_active_s: float = 30.0
    member_timeout_s: float = 60.0
    bus_timeout_s: float = 90.0
    max_extrapolation_s: float = 20.0
    speed_smoothing: float = 0.3  # EWMA weight of the newest rider speed
    avg_speed_smoothing: float = 0.05  # slower EWMA for arrival estimates


@dataclass
class EtaParams:
    bin_m: float = 200.0
    floor_speed_mps: float = 2.0  # never assume slower than ~7 km/h
    live_weight_scale_m: float = 800.0  # live speed dominates the first ~800 m
    min_coverage: float = 0.5
    max_eta_s: float = 3600.0


@dataclass
class TrustParams:
    initial: float = 0.3
    gain_per_confirmed_ping: float = 0.01
    loss_per_drop: float = 0.05
    minimum: float = 0.05


@dataclass
class Params:
    validation: ValidationParams = field(default_factory=ValidationParams)
    matching: MatchingParams = field(default_factory=MatchingParams)
    fusion: FusionParams = field(default_factory=FusionParams)
    eta: EtaParams = field(default_factory=EtaParams)
    trust: TrustParams = field(default_factory=TrustParams)
    trim_trip_ends_m: float = 200.0


REPO_ROOT = Path(__file__).resolve().parents[2]


@dataclass
class Settings:
    """Runtime settings, read from environment variables."""

    routes_dir: Path = REPO_ROOT / "data" / "routes"
    data_dir: Path = REPO_ROOT / "data" / "runtime"
    redis_url: str | None = None
    broadcast_interval_s: float = 2.0
    retention_days: int = 30
    timezone_offset_h: float = 6.0  # Asia/Dhaka, for hour-of-day statistics
    cors_origins: tuple[str, ...] = ("*",)
    admin_token: str | None = None  # None: a random one is made at start-up and printed
    demo: bool = False  # simulated buses on every route (see demo.py); for a public demo link
    demo_headway_min: float = 15.0
    demo_routes: tuple[str, ...] = ()  # empty: every route

    @classmethod
    def from_env(cls) -> "Settings":
        s = cls()
        if v := os.getenv("BUSKOTHAY_ROUTES_DIR"):
            s.routes_dir = Path(v)
        if v := os.getenv("BUSKOTHAY_DATA_DIR"):
            s.data_dir = Path(v)
        s.redis_url = os.getenv("REDIS_URL") or None
        if v := os.getenv("BROADCAST_INTERVAL_S"):
            s.broadcast_interval_s = float(v)
        if v := os.getenv("RETENTION_DAYS"):
            s.retention_days = int(v)
        s.admin_token = os.getenv("ADMIN_TOKEN") or None
        s.demo = os.getenv("BUSKOTHAY_DEMO", "").strip().lower() in ("1", "true", "yes", "on")
        if v := os.getenv("DEMO_HEADWAY_MIN"):
            s.demo_headway_min = float(v)
        if v := os.getenv("DEMO_ROUTES"):
            s.demo_routes = tuple(r.strip() for r in v.split(",") if r.strip())
        if v := os.getenv("CORS_ORIGINS"):
            s.cors_origins = tuple(o.strip() for o in v.split(",") if o.strip())
        return s
