"""Evaluate BusKothay on labelled trips recorded by testers.

    python -m simulator.labelled_eval data/labelled                # trips you recorded
    python -m simulator.labelled_eval --synthetic                  # demo on generated trips
    python -m simulator.labelled_eval --export-synthetic data/labelled_sample

Measures, against what the tester recorded:

* ride detection: which trips the phone's rules (a copy of RideDetector.kt)
  call a bus ride, per travel mode, against a speed-only baseline,
* route matching: whether the server confirms the right route, and how fast,
* arrival estimates: error at each stop the tester tapped, for the baseline and
  for the segment model trained on earlier trips (70/30 split by start time).
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path

from buskothay.eta import EtaEstimator, SegmentPaceModel, hour_of_day
from buskothay.geo import haversine_m
from buskothay.labelled import LabelledTrip, load_dir, parse_trip
from buskothay.models import Ping
from buskothay.pipeline import Pipeline
from buskothay.ride_features import DEFAULT_MODEL, RideClassifier
from buskothay.ride_rules import RideDetector, RideState
from buskothay.routes import RouteNetwork

from .evaluate import _pct
from .synth import build_labelled_trips

REPO = Path(__file__).resolve().parents[1]


def detect_ride(
    trip: LabelledTrip, network: RouteNetwork, classifier: RideClassifier | None = None
) -> tuple[bool, float | None]:
    """Did the phone's detector call this a bus ride, and after how many seconds?

    Without a classifier this is version 1 (rules only); with one, version 2.
    """
    det = RideDetector(
        [r.coords_latlon for r in network.routes.values()],
        classifier=classifier,
        bus_stops=[(s.lat, s.lon) for s in network.stops.values()],
    )
    for f in trip.fixes:
        if det.on_fix(f.ts, f.lat, f.lon, f.accuracy_m, f.speed_mps) == RideState.RIDING:
            return True, f.ts - trip.fixes[0].ts
    return False, None


def speed_only_baseline(trip: LabelledTrip, min_speed: float = 3.0, sustain_s: float = 60.0) -> bool:
    """'In a vehicle' by speed alone, roughly what activity recognition gives."""
    since = None
    for f in trip.fixes:
        if (f.speed_mps or 0.0) >= min_speed:
            since = f.ts if since is None else since
            if f.ts - since >= sustain_s:
                return True
        else:
            since = None
    return False


def run_bus_trip(trip: LabelledTrip, network: RouteNetwork, pace: SegmentPaceModel | None, learn: bool):
    """Feed one bus trip through a fresh pipeline; return (confirmations, eta errors base, eta errors model)."""
    pipe = Pipeline(network, pace_model=pace if pace is not None else SegmentPaceModel(), learn=learn)
    base = EtaEstimator(model=None, use_model=False)
    dev = f"lab-{trip.name}"
    first: tuple[float, str] | None = None
    err_base: list[float] = []
    err_model: list[float] = []
    next_eta_check = 0.0
    for f in trip.fixes:
        res = pipe.ingest(Ping(dev, f.ts, f.lat, f.lon, accuracy_m=min(f.accuracy_m, 70.0), speed_mps=f.speed_mps), now=f.ts)
        m = res.match
        if m is None or not m.confirmed or m.best is None:
            continue
        if first is None:
            first = (f.ts - trip.fixes[0].ts, m.best)
        if f.ts < next_eta_check:
            continue
        next_eta_check = f.ts + 30
        variant = network.variants[m.best]
        bus = next((v for v in pipe.bus_views(f.ts).get(m.best, []) if dev in v.member_ids), None)
        if bus is None:
            continue
        hour = hour_of_day(f.ts, pipe.tz_offset_h)
        for tap_ts, lat, lon in trip.stops:
            if not (f.ts < tap_ts <= f.ts + 1200):
                continue
            st = min(variant.stops, key=lambda s: haversine_m(s.stop.lat, s.stop.lon, lat, lon))
            if haversine_m(st.stop.lat, st.stop.lon, lat, lon) > 80 or st.s <= bus.s + 30:
                continue
            actual = tap_ts - f.ts
            e_b = base.estimate(m.best, bus.s, bus.avg_speed_mps, st.s, hour)
            if e_b is not None:
                err_base.append(abs(e_b - actual))
            if pace is not None:
                e_m = pipe.eta.estimate(m.best, bus.s, bus.avg_speed_mps, st.s, hour)
                if e_m is not None:
                    err_model.append(abs(e_m - actual))
    return first, err_base, err_model


def evaluate(trips: list[LabelledTrip], network: RouteNetwork, classifier: RideClassifier | None = None) -> str:
    rows = []
    # 1) ride detection per travel mode
    by_label: dict[str, Counter] = defaultdict(Counter)
    delays = []
    for t in trips:
        detected, after = detect_ride(t, network)
        c = by_label[t.label]
        c["trips"] += 1
        c["rules"] += int(detected)
        if classifier is not None:
            c["v2"] += int(detect_ride(t, network, classifier)[0])
        c["speed"] += int(speed_only_baseline(t))
        if detected and t.label == "bus" and after is not None:
            delays.append(after)
    rows.append("## Ride detection on the phone\n")
    rows.append("Share of trips called a bus ride. A bus trip should be detected; every other mode should not.\n")
    v2_head = " v2: rules + classifier |" if classifier is not None else ""
    rows.append(f"| Travel mode | Trips | By speed alone (baseline) | v1: rules |{v2_head}")
    rows.append("| --- | --- | --- | --- |" + (" --- |" if classifier is not None else ""))
    for label in sorted(by_label, key=lambda k: (k != "bus", k)):
        c = by_label[label]
        n = c["trips"]
        v2_cell = f" {c['v2']} ({c['v2'] / n:.0%}) |" if classifier is not None else ""
        rows.append(f"| {label} | {n} | {c['speed']} ({c['speed'] / n:.0%}) | {c['rules']} ({c['rules'] / n:.0%}) |{v2_cell}")
    if delays:
        rows.append(f"\nBus rides were detected a median {_pct(delays, 0.5):.0f} s after boarding.\n")

    # 2) route matching and 3) arrivals, on bus trips
    bus = sorted((t for t in trips if t.label == "bus"), key=lambda t: t.started)
    if bus:
        split = max(1, int(len(bus) * 0.7)) if len(bus) >= 4 else 0
        pace = None
        if split:
            pace = SegmentPaceModel()
            for t in bus[:split]:
                run_bus_trip(t, network, pace, learn=True)
        test = bus[split:] if split else bus
        confirmed = correct = 0
        conf_times: list[float] = []
        eb: list[float] = []
        em: list[float] = []
        for t in bus:
            first, _, _ = run_bus_trip(t, network, None, learn=False)
            if first is not None:
                confirmed += 1
                conf_times.append(first[0])
                correct += int(t.route_id is None or first[1].split(":")[0] == t.route_id)
        for t in test:
            _, b, m = run_bus_trip(t, network, pace, learn=False)
            eb += b
            em += m
        rows.append("## Route matching on the server\n")
        rows.append("| Metric | Result |")
        rows.append("| --- | --- |")
        rows.append(f"| Bus trips with a confirmed route | {confirmed} of {len(bus)} |")
        rows.append(f"| Confirmed on the route the tester rode | {correct} of {confirmed} |")
        if conf_times:
            rows.append(f"| Time to confirm (median / 90th pct) | {_pct(conf_times, 0.5):.0f} s / {_pct(conf_times, 0.9):.0f} s |")
        rows.append("\n## Arrival estimates at the stops the tester tapped\n")
        rows.append(f"Trained on the first {split} bus trips, tested on the other {len(test)}.\n")
        rows.append("| Estimator | Checks | Median error | 90th pct error |")
        rows.append("| --- | --- | --- | --- |")
        if eb:
            rows.append(f"| Baseline (distance / speed) | {len(eb)} | {_pct(eb, 0.5) / 60:.1f} min | {_pct(eb, 0.9) / 60:.1f} min |")
        if em:
            rows.append(f"| Segment model | {len(em)} | {_pct(em, 0.5) / 60:.1f} min | {_pct(em, 0.9) / 60:.1f} min |")
        if not eb and not em:
            rows.append("| (no stop taps after the route was confirmed) | 0 | - | - |")
    counts = Counter(t.label for t in trips)
    head = [
        "# BusKothay evaluation on labelled trips",
        "",
        f"{len(trips)} trips: " + ", ".join(f"{n} {label}" for label, n in counts.most_common()) + ".",
        "",
    ]
    return "\n".join(head + rows) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description="Evaluate BusKothay on labelled trips")
    ap.add_argument("folder", nargs="?", help="folder of labelled .jsonl trips (e.g. data/runtime/labelled)")
    ap.add_argument("--routes", default=str(REPO / "data" / "sample-routes"))
    ap.add_argument("--synthetic", action="store_true", help="evaluate on generated trips instead")
    ap.add_argument("--export-synthetic", metavar="DIR", help="write generated trips to DIR and exit")
    ap.add_argument("--out", help="write the markdown report to this file")
    ap.add_argument("--model", default=str(DEFAULT_MODEL), help="ride classifier for v2 (ml/ride_model.json)")
    args = ap.parse_args()
    network = RouteNetwork.from_geojson_dir(args.routes)
    if args.export_synthetic:
        out = Path(args.export_synthetic)
        out.mkdir(parents=True, exist_ok=True)
        for name, text in build_labelled_trips(network):
            (out / name).write_text(text, encoding="utf-8")
        print(f"wrote synthetic labelled trips to {out}")
        return
    if args.synthetic:
        trips = [parse_trip(text, name=Path(name).stem) for name, text in build_labelled_trips(network)]
    elif args.folder:
        trips = load_dir(args.folder)
    else:
        ap.error("give a folder of labelled trips, or --synthetic")
    classifier = RideClassifier.load(args.model) if Path(args.model).is_file() else None
    report = evaluate(trips, network, classifier)
    if args.synthetic:
        report = report.replace("# BusKothay evaluation on labelled trips",
                                "# BusKothay evaluation on labelled trips (synthetic demo)", 1)
    if args.out:
        Path(args.out).write_text(report, encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
