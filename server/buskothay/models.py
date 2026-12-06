"""Data models shared by the pipeline and the API."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from typing import Any


def parse_timestamp(value: Any) -> float:
    """Accept unix seconds, unix milliseconds or an ISO-8601 string."""
    if isinstance(value, bool):
        raise ValueError("timestamp must be a number or ISO string")
    if isinstance(value, (int, float)):
        ts = float(value)
        if ts > 1e12:  # milliseconds, as Android's Location.getTime() returns
            ts /= 1000.0
        return ts
    if isinstance(value, str):
        text = value.strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(text)
        except ValueError as exc:
            raise ValueError(f"bad timestamp: {value!r}") from exc
        if dt.tzinfo is None:
            raise ValueError("timestamp needs a timezone (use Z for UTC)")
        return dt.timestamp()
    raise ValueError("timestamp must be a number or ISO string")


def _num(d: dict, key: str, required: bool = False) -> float | None:
    v = d.get(key)
    if v is None:
        if required:
            raise ValueError(f"missing field: {key}")
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ValueError(f"field {key} must be a number")
    f = float(v)
    if not math.isfinite(f):
        raise ValueError(f"field {key} must be finite")
    return f


@dataclass(frozen=True, slots=True)
class Ping:
    """One position report from a rider's phone."""

    device_id: str
    ts: float  # unix seconds
    lat: float
    lon: float
    accuracy_m: float = 10.0
    speed_mps: float | None = None
    bearing: float | None = None
    is_mock: bool = False
    route_id: str | None = None  # the bus the rider says they are on, if they picked one

    @classmethod
    def from_dict(cls, d: Any) -> "Ping":
        if not isinstance(d, dict):
            raise ValueError("ping must be a JSON object")
        device_id = d.get("device_id")
        if not isinstance(device_id, str) or not (1 <= len(device_id) <= 64):
            raise ValueError("device_id must be a string of 1 to 64 characters")
        if "ts" not in d:
            raise ValueError("missing field: ts")
        accuracy = _num(d, "accuracy_m")
        route_id = d.get("route_id")
        if route_id is not None and (not isinstance(route_id, str) or not (1 <= len(route_id) <= 40)):
            raise ValueError("route_id must be a string of 1 to 40 characters")
        return cls(
            device_id=device_id,
            ts=parse_timestamp(d["ts"]),
            lat=_num(d, "lat", required=True),  # type: ignore[arg-type]
            lon=_num(d, "lon", required=True),  # type: ignore[arg-type]
            accuracy_m=accuracy if accuracy is not None else 10.0,
            speed_mps=_num(d, "speed_mps"),
            bearing=_num(d, "bearing"),
            is_mock=bool(d.get("is_mock", False)),
            route_id=route_id or None,
        )
