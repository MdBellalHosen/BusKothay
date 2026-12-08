"""Send simulated or recorded trips to a running BusKothay server.

Live demo with zero real riders (server running on localhost:8000):

    python -m simulator.replay --url http://localhost:8000 --speedup 4

Replay recorded traces (JSON Lines, one ping per line, as the rider app's
debug build exports them):

    python -m simulator.replay --traces data/traces/sample

Export a synthetic scenario as traces, e.g. to share a test case:

    python -m simulator.replay --export data/traces/sample --window 300

Only the Python standard library is used; pings are POSTed to /pings in
small batches. Timestamps are shifted to "now" so the server accepts them.
Use a separate data folder for demos (BUSKOTHAY_DATA_DIR), because a sped-up
replay teaches the arrival model unrealistic speeds.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from dataclasses import asdict
from pathlib import Path

from buskothay.models import Ping
from buskothay.routes import RouteNetwork

from .synth import build_scenario

REPO = Path(__file__).resolve().parents[1]


def load_traces(folder: Path) -> list[Ping]:
    pings: list[Ping] = []
    for f in sorted(folder.glob("*.jsonl")):
        with f.open(encoding="utf-8") as fh:
            for line in fh:
                if line.strip():
                    pings.append(Ping.from_dict(json.loads(line)))
    pings.sort(key=lambda p: p.ts)
    return pings


def export_traces(pings: list[Ping], folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / "synthetic.jsonl"
    with out.open("w", encoding="utf-8") as fh:
        for p in pings:
            d = {k: v for k, v in asdict(p).items() if v is not None and v is not False}
            d["ts"] = round(d["ts"], 1)
            d["lat"] = round(d["lat"], 6)
            d["lon"] = round(d["lon"], 6)
            fh.write(json.dumps(d, separators=(",", ":")) + "\n")
    return out


def post(url: str, batch: list[dict]) -> list[dict]:
    req = urllib.request.Request(
        url.rstrip("/") + "/pings",
        data=json.dumps(batch).encode(),
        headers={"content-type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read())


def replay(pings: list[Ping], url: str, speedup: float, batch_s: float = 1.0) -> None:
    if not pings:
        print("nothing to replay")
        return
    t_first = pings[0].ts
    wall0 = time.time()
    sent = accepted = 0
    i = 0
    while i < len(pings):
        # everything due within the next batch window
        sim_now = t_first + (time.time() - wall0) * speedup + batch_s * speedup
        batch = []
        while i < len(pings) and pings[i].ts <= sim_now:
            p = pings[i]
            d = asdict(p)
            d["ts"] = wall0 + (p.ts - t_first) / speedup
            batch.append(d)
            i += 1
        if batch:
            for k in range(0, len(batch), 50):
                acks = post(url, batch[k : k + 50])
                sent += len(acks)
                accepted += sum(1 for a in acks if a.get("ok"))
            print(f"\rsent {sent} pings, accepted {accepted}, {len(pings) - i} left", end="", flush=True)
        time.sleep(batch_s)
    print()


def main() -> None:
    ap = argparse.ArgumentParser(description="Replay trips into a BusKothay server")
    ap.add_argument("--url", default="http://localhost:8000")
    ap.add_argument("--routes", default=str(REPO / "data" / "routes"))
    ap.add_argument("--only", help="comma-separated route ids to simulate, e.g. ramjan,bikash (default: all)")
    ap.add_argument("--hints", type=float, default=0.8, help="share of riders who pick their bus in the app")
    ap.add_argument("--traces", help="folder of recorded .jsonl traces (default: synthetic)")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--window", type=float, default=3600.0, help="seconds of bus departures to simulate")
    ap.add_argument(
        "--headway", type=float, help="minutes between buses of a route, each way (default 15; 6 with --only)"
    )
    ap.add_argument("--riders", type=float, default=0.5, help="extra riders per bus who share part of the trip")
    ap.add_argument("--interval", type=float, default=15.0, help="seconds between a rider's pings")
    ap.add_argument("--fakes", type=int, default=6, help="fake devices (teleporter, spoofer, walker)")
    ap.add_argument("--speedup", type=float, default=1.0)
    ap.add_argument("--export", help="write the synthetic scenario to this folder and exit")
    args = ap.parse_args()

    if args.traces:
        pings = load_traces(Path(args.traces))
    else:
        network = RouteNetwork.from_geojson_dir(args.routes)
        only = {x.strip() for x in args.only.split(",")} if args.only else None
        if only and not only <= set(network.routes):
            sys.exit(f"unknown route id(s): {', '.join(sorted(only - set(network.routes)))}")
        headway = args.headway or (6.0 if only else 15.0)
        print("Building simulated buses (up to a minute for all routes)...", flush=True)
        scenario = build_scenario(
            network,
            seed=args.seed,
            window_s=args.window,
            riders_per_bus=args.riders,
            fakes=args.fakes,
            hint_share=args.hints,
            route_ids=only,
            headway_s=(headway * 60 * 0.75, headway * 60 * 1.25),
            ping_interval_s=args.interval,
            warm_start=True,
            full_trip_riders=1,  # every simulated bus has someone sharing from end to end
        )
        pings = scenario.pings
        print(f"{len(scenario.runs)} buses, {len(scenario.riders)} riders, {len(pings)} pings")
    if args.export:
        print(f"wrote {export_traces(pings, Path(args.export))}")
        return
    try:
        replay(pings, args.url, args.speedup)
    except urllib.error.URLError as exc:
        sys.exit(f"cannot reach {args.url}: {exc}. Is the server running?")


if __name__ == "__main__":
    main()
