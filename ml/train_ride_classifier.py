"""Train ride detection v2: is this stretch of movement a bus ride?

    pip install -r ml/requirements.txt
    python -m ml.train_ride_classifier                         # synthetic trips (until real ones exist)
    python -m ml.train_ride_classifier data/runtime/labelled   # labelled trips recorded with the app

Writes the model to ml/ride_model.json and to the Android app's assets, plus
test vectors that check the app computes exactly the same features.
Train on real labelled trips before the pilot results are reported.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression

from buskothay.labelled import LabelledTrip, load_dir, parse_trip
from buskothay.ride_features import FEATURE_NAMES, RideClassifier, WindowFix, compute_features
from buskothay.ride_rules import RideDetector, RideState
from buskothay.routes import RouteNetwork
from simulator.synth import build_labelled_trips

ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / "ml" / "ride_model.json"
ANDROID_MODEL = ROOT / "android" / "app" / "src" / "main" / "assets" / "ride_model.json"
VECTORS = ROOT / "ml" / "test_vectors.json"
ANDROID_VECTORS = ROOT / "android" / "app" / "src" / "test" / "resources" / "ride_test_vectors.json"
WINDOW_S = 300.0


def bus_stops(network: RouteNetwork) -> list[tuple[float, float]]:
    return [(s.lat, s.lon) for s in network.stops.values()]


def windows(trip: LabelledTrip, step_s: float = 30.0) -> list[list[WindowFix]]:
    """Stretches the phone would judge: from 2 minutes into the trip, up to 5 minutes long."""
    fixes = [WindowFix(f.ts, f.lat, f.lon, f.speed_mps) for f in trip.fixes]
    out = []
    end = fixes[0].ts + 120.0
    while end <= fixes[-1].ts:
        w = [f for f in fixes if end - WINDOW_S <= f.ts <= end]
        if len(w) >= 10:
            out.append(w)
        end += step_s
    return out


def dataset(trips: list[LabelledTrip], stops) -> tuple[np.ndarray, np.ndarray]:
    xs, ys = [], []
    for t in trips:
        for w in windows(t):
            f = compute_features(w, stops)
            if f[0] < 1.8:  # walking pace: the rules already say no
                continue
            xs.append(f)
            ys.append(1 if t.label == "bus" else 0)
    return np.array(xs, dtype=float), np.array(ys, dtype=int)


def train(x: np.ndarray, y: np.ndarray, note: str) -> dict:
    mean = x.mean(axis=0)
    scale = x.std(axis=0)
    scale[scale == 0] = 1.0
    clf = LogisticRegression(C=1.0, class_weight="balanced", max_iter=2000)
    clf.fit((x - mean) / scale, y)
    return {
        "version": 1,
        "features": list(FEATURE_NAMES),
        "mean": [round(float(v), 6) for v in mean],
        "scale": [round(float(v), 6) for v in scale],
        "weights": [round(float(v), 6) for v in clf.coef_[0]],
        "bias": round(float(clf.intercept_[0]), 6),
        "threshold": 0.7,
        "votes": 6,
        "window_s": WINDOW_S,
        "trained_on": note,
    }


def trip_report(trips: list[LabelledTrip], network: RouteNetwork, model: RideClassifier | None) -> dict[str, Counter]:
    lines = [r.coords_latlon for r in network.routes.values()]
    stops = bus_stops(network)
    out: dict[str, Counter] = defaultdict(Counter)
    for t in trips:
        det = RideDetector(lines, classifier=model, bus_stops=stops)
        hit = any(det.on_fix(f.ts, f.lat, f.lon, f.accuracy_m, f.speed_mps) == RideState.RIDING for f in t.fixes)
        out[t.label]["trips"] += 1
        out[t.label]["bus"] += int(hit)
    return out


def synthetic(network: RouteNetwork, seeds) -> list[LabelledTrip]:
    trips = []
    for seed in seeds:
        for name, text in build_labelled_trips(network, seed=seed, bus_trips=18, other_trips=4):
            trips.append(parse_trip(text, name=f"s{seed}-{Path(name).stem}"))
    return trips


def write_vectors(trips: list[LabelledTrip], stops, model: RideClassifier) -> None:
    cases = []
    for label in ("bus", "car", "rickshaw", "cng"):
        t = next((t for t in trips if t.label == label), None)
        if t is None:
            continue
        w = windows(t)
        if not w:
            continue
        win = w[min(3, len(w) - 1)]
        feats = compute_features(win, stops)
        cases.append({
            "label": label,
            "fixes": [[f.ts, f.lat, f.lon, f.speed] for f in win],
            "features": feats,
            "probability": model.probability(feats),
        })
    data = {"bus_stops": [list(s) for s in stops], "cases": cases}
    for path in (VECTORS, ANDROID_VECTORS):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser(description="Train BusKothay ride detection v2")
    ap.add_argument("folders", nargs="*", help="folders of labelled trips; default: synthetic trips")
    ap.add_argument("--routes", default=str(ROOT / "data" / "sample-routes"))
    args = ap.parse_args()
    network = RouteNetwork.from_geojson_dir(args.routes)
    stops = bus_stops(network)

    if args.folders:
        trips = sorted((t for f in args.folders for t in load_dir(f)), key=lambda t: t.started)
        cut = int(len(trips) * 0.7)
        train_trips, test_trips = trips[:cut], trips[cut:]
        note = f"{len(train_trips)} labelled trips from {', '.join(args.folders)}"
    else:
        train_trips = synthetic(network, seeds=range(101, 106))
        test_trips = synthetic(network, seeds=range(201, 203))
        note = f"SYNTHETIC: {len(train_trips)} generated trips. Retrain on real labelled trips."

    x, y = dataset(train_trips, stops)
    print(f"training on {len(y)} windows ({int(y.sum())} bus) from {len(train_trips)} trips")
    model_dict = train(x, y, note)
    model = RideClassifier.from_dict(model_dict)

    for path in (MODEL, ANDROID_MODEL):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(model_dict, indent=2) + "\n", encoding="utf-8")
    write_vectors(test_trips or train_trips, stops, model)

    v1 = trip_report(test_trips, network, None)
    v2 = trip_report(test_trips, network, model)
    print(f"\nHeld-out trips: {len(test_trips)}. Share called a bus ride:")
    print(f"{'mode':<10} {'trips':>5} {'rules v1':>9} {'v2':>6}")
    for label in sorted(v1, key=lambda k: (k != "bus", k)):
        n = v1[label]["trips"]
        print(f"{label:<10} {n:>5} {v1[label]['bus'] / n:>9.0%} {v2[label]['bus'] / n:>6.0%}")
    print(f"\nwrote {MODEL.relative_to(ROOT)} and {ANDROID_MODEL.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
