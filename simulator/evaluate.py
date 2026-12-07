"""Offline evaluation of the server pipeline on synthetic scenarios.

    python -m simulator.evaluate                 # print the report
    python -m simulator.evaluate --out docs/evaluation.md

A training scenario fills the arrival model; a separate test scenario (a
different random seed, learning switched off) is then scored against ground
truth for every PRD metric that can be measured without real phones.
"""

from __future__ import annotations

import argparse
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from buskothay.config import Params
from buskothay.eta import EtaEstimator, SegmentPaceModel, hour_of_day
from buskothay.pipeline import Pipeline
from buskothay.routes import RouteNetwork

from .synth import Scenario, build_scenario

REPO = Path(__file__).resolve().parents[1]


def run(pipeline: Pipeline, scenario: Scenario, tick_every: float = 5.0, on_tick=None, on_result=None) -> float:
    """Feed a scenario through the pipeline in time order. Returns CPU seconds."""
    next_tick = scenario.start
    cpu = 0.0
    for ping in scenario.pings:
        while next_tick <= ping.ts:
            pipeline.tick(next_tick)
            if on_tick:
                on_tick(next_tick)
            next_tick += tick_every
        t0 = time.perf_counter()
        res = pipeline.ingest(ping, now=ping.ts)
        cpu += time.perf_counter() - t0
        if on_result:
            on_result(ping, res)
    while next_tick <= scenario.end + 200:
        pipeline.tick(next_tick)
        if on_tick:
            on_tick(next_tick)
        next_tick += tick_every
    return cpu


def _pct(values: list[float], q: float) -> float:
    if not values:
        return float("nan")
    vs = sorted(values)
    k = (len(vs) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(vs) - 1)
    return vs[lo] + (vs[hi] - vs[lo]) * (k - lo)


@dataclass
class Report:
    pings: int = 0
    real_pings: int = 0
    fake_pings: int = 0
    real_dropped: Counter = field(default_factory=Counter)
    fake_devices: int = 0
    fakes_on_map: set = field(default_factory=set)
    riders: int = 0
    confirm_delays: list[float] = field(default_factory=list)
    never_confirmed: int = 0
    wrong_first_confirm: int = 0
    confirmed_pings: int = 0
    confirmed_correct: int = 0
    ambiguous_pings: int = 0
    ambiguous_has_truth: int = 0
    nearest_line_correct: int = 0
    nearest_line_total: int = 0
    active_bus_ticks: int = 0
    covered_bus_ticks: int = 0
    covered_any_ticks: int = 0
    displayed: int = 0
    duplicates: int = 0
    mixed: int = 0
    pos_errors: list[float] = field(default_factory=list)
    eta_err_model: list[float] = field(default_factory=list)
    eta_err_base: list[float] = field(default_factory=list)
    cpu_per_ping_ms: float = 0.0
    train_trips: int = 0

    def to_markdown(self, seed_train: int, seed_test: int) -> str:
        rows = []

        def row(metric: str, value: str, target: str) -> None:
            rows.append(f"| {metric} | {value} | {target} |")

        drop_total = sum(self.real_dropped.values())
        acc = self.confirmed_correct / self.confirmed_pings if self.confirmed_pings else float("nan")
        base_acc = self.nearest_line_correct / self.nearest_line_total if self.nearest_line_total else float("nan")
        cov = self.covered_bus_ticks / self.active_bus_ticks if self.active_bus_ticks else float("nan")
        row("Route matching: confirmed pings on the right route and direction", f"{acc:.1%}", ">= 90%")
        row("Baseline: nearest route line to the raw point", f"{base_acc:.1%}", "-")
        amb = self.ambiguous_has_truth / self.ambiguous_pings if self.ambiguous_pings else float("nan")
        row("Not yet confirmed: true route among the candidates shown", f"{amb:.1%}", "-")
        row("Riders confirmed on the wrong route first", f"{self.wrong_first_confirm} of {self.riders}", "-")
        row("Riders never confirmed (rode only a road shared by several routes)", f"{self.never_confirmed} of {self.riders}", "-")
        row(
            "Time to confirm the route (median / 90th pct)",
            f"{_pct(self.confirm_delays, 0.5):.0f} s / {_pct(self.confirm_delays, 0.9):.0f} s",
            "-",
        )
        cov_any = self.covered_any_ticks / self.active_bus_ticks if self.active_bus_ticks else float("nan")
        row("Active buses shown with a confirmed route", f"{cov:.1%}", "-")
        row("Active buses shown at all (confirmed, or as \"route A or B\")", f"{cov_any:.1%}", "-")
        row("Duplicate buses (one real bus shown twice)", f"{self.duplicates / max(self.displayed, 1):.1%} of shown", "-")
        row("Mixed buses (riders of two real buses merged)", f"{self.mixed / max(self.displayed, 1):.1%} of shown", "-")
        row(
            "Bus position error (median / 90th pct)",
            f"{_pct(self.pos_errors, 0.5):.0f} m / {_pct(self.pos_errors, 0.9):.0f} m",
            "median < 100 m",
        )
        row(
            "Arrival error, segment model (median / 90th pct)",
            f"{_pct(self.eta_err_model, 0.5) / 60:.1f} min / {_pct(self.eta_err_model, 0.9) / 60:.1f} min",
            "median < 3 min",
        )
        row(
            "Arrival error, baseline distance/speed (median / 90th pct)",
            f"{_pct(self.eta_err_base, 0.5) / 60:.1f} min / {_pct(self.eta_err_base, 0.9) / 60:.1f} min",
            "-",
        )
        row("Fake devices that ever appeared on the map", f"{len(self.fakes_on_map)} of {self.fake_devices}", "0")
        row("Real pings dropped (simulated GPS outliers)", f"{drop_total} of {self.real_pings} ({drop_total / max(self.real_pings, 1):.2%})", "-")
        row("Server CPU per ping", f"{self.cpu_per_ping_ms:.2f} ms", "-")
        drops = ", ".join(f"{k}: {v}" for k, v in self.real_dropped.most_common()) or "none"
        return "\n".join(
            [
                "# BusKothay evaluation (synthetic data)",
                "",
                "These numbers come from **simulated** buses and riders on the three sample routes, not from real phones.",
                "They show that the pipeline works end to end and give a baseline to beat; the real evaluation uses",
                "recorded trips from the pilot (see docs/PRD.md, Evaluation plan).",
                "",
                f"Training scenario seed {seed_train} ({self.train_trips} stored trips trained the arrival model); "
                f"test scenario seed {seed_test}: {self.riders} riders, {self.real_pings} real pings, "
                f"{self.fake_pings} pings from fake devices.",
                "",
                "| Metric | Result | PRD target |",
                "| --- | --- | --- |",
                *rows,
                "",
                f"Real pings dropped by reason: {drops}.",
                "",
                "Regenerate with `python -m simulator.evaluate --out docs/evaluation.md`.",
                "",
            ]
        )


def evaluate(
    network: RouteNetwork,
    seed_train: int = 1,
    seed_test: int = 2,
    params: Params | None = None,
    window_s: float = 3600.0,
) -> Report:
    params = params or Params()

    # 1) training day: learn segment paces
    train = build_scenario(network, seed=seed_train, window_s=window_s)
    pace = SegmentPaceModel(params.eta.bin_m)
    p_train = Pipeline(network, params, pace_model=pace)
    run(p_train, train)
    p_train.trips.finish_all()

    # 2) test day with learning off
    test = build_scenario(network, seed=seed_test, window_s=window_s)
    pipe = Pipeline(network, params, pace_model=pace, learn=False)
    base_eta = EtaEstimator(params.eta, None, use_model=False)
    rep = Report(train_trips=p_train.trips.stored)
    rep.pings = len(test.pings)
    rep.fake_devices = len(test.fake_devices)
    rep.riders = len(test.riders)

    first_confirm: dict[str, tuple[float, str]] = {}

    def on_result(ping, res) -> None:
        dev = ping.device_id
        truth = test.riders.get(dev)
        if truth is None:
            rep.fake_pings += 1
            return
        rep.real_pings += 1
        if not res.accepted:
            rep.real_dropped[res.reason] += 1
            return
        m = res.match
        if m is None or not m.on_network:
            return
        # baseline: nearest route line to the raw point
        x, y = network.proj.to_xy(ping.lat, ping.lon)
        nearest = min(network.variants.values(), key=lambda v: v.project(x, y).offset)
        rep.nearest_line_total += 1
        rep.nearest_line_correct += int(nearest.key == truth.variant_key)
        if not m.confirmed and m.candidates:
            rep.ambiguous_pings += 1
            rep.ambiguous_has_truth += int(any(k == truth.variant_key for k, _ in m.candidates))
        if m.confirmed:
            if dev not in first_confirm:
                first_confirm[dev] = (ping.ts, m.best)
            rep.confirmed_pings += 1
            rep.confirmed_correct += int(m.best == truth.variant_key)

    riders_by_bus: dict[str, list[str]] = defaultdict(list)
    for r in test.riders.values():
        riders_by_bus[r.bus_id].append(r.device_id)

    def on_tick(now: float) -> None:
        views = pipe.bus_views(now)
        # true buses with a rider who is sharing right now
        active = {
            bus_id
            for bus_id, devs in riders_by_bus.items()
            if any(test.riders[d].share_start + 20 <= now <= test.riders[d].share_end for d in devs)
        }
        rep.active_bus_ticks += len(active)
        seen: Counter = Counter()
        seen_any: set = set()
        do_eta = int(now) % 30 == 0
        hour = hour_of_day(now, pipe.tz_offset_h)
        for vkey, vs in views.items():
            variant = network.variants[vkey]
            for v in vs:
                rep.fakes_on_map.update(d for d in v.member_ids if d in test.fake_devices)
                if v.riders == 0:
                    continue
                if not v.confirmed:
                    for d in v.member_ids:
                        rt = test.riders.get(d)
                        if rt is not None and rt.variant_key == vkey:
                            seen_any.add(rt.bus_id)
                    continue
                rep.displayed += 1
                truths = Counter(test.riders[d].bus_id for d in v.member_ids if d in test.riders)
                if not truths:
                    continue
                if len(truths) > 1:
                    rep.mixed += 1
                bus_id, _ = truths.most_common(1)[0]
                run_truth = test.runs[bus_id]
                if run_truth.variant_key != vkey:
                    continue
                seen[bus_id] += 1
                seen_any.add(bus_id)
                true_s = run_truth.s_at(now)
                if true_s is not None:
                    rep.pos_errors.append(abs(v.s - true_s))
                if do_eta and true_s is not None:
                    for st in variant.stops:
                        if st.s <= v.s + 30:
                            continue
                        actual = run_truth.arrival_time(st.s)
                        if actual is None or actual - now > 1200 or actual < now:
                            continue
                        e_model = pipe.eta.estimate(vkey, v.s, v.avg_speed_mps, st.s, hour)
                        e_base = base_eta.estimate(vkey, v.s, v.avg_speed_mps, st.s, hour)
                        if e_model is not None:
                            rep.eta_err_model.append(abs(e_model - (actual - now)))
                        if e_base is not None:
                            rep.eta_err_base.append(abs(e_base - (actual - now)))
        rep.covered_bus_ticks += sum(1 for b in active if seen[b] > 0)
        rep.covered_any_ticks += sum(1 for b in active if b in seen_any)
        rep.duplicates += sum(c - 1 for c in seen.values() if c > 1)

    cpu = run(pipe, test, on_tick=on_tick, on_result=on_result)
    rep.cpu_per_ping_ms = 1000 * cpu / max(len(test.pings), 1)

    for dev, truth in test.riders.items():
        fc = first_confirm.get(dev)
        if fc is None:
            rep.never_confirmed += 1
            continue
        rep.confirm_delays.append(fc[0] - truth.share_start)
        if fc[1] != truth.variant_key:
            rep.wrong_first_confirm += 1
    return rep


def main() -> None:
    ap = argparse.ArgumentParser(description="Evaluate the BusKothay pipeline on synthetic trips")
    ap.add_argument("--routes", default=str(REPO / "data" / "sample-routes"))
    ap.add_argument("--seed-train", type=int, default=1)
    ap.add_argument("--seed-test", type=int, default=2)
    ap.add_argument("--window", type=float, default=3600.0, help="seconds of bus departures per scenario")
    ap.add_argument("--out", help="write the markdown report to this file")
    args = ap.parse_args()
    network = RouteNetwork.from_geojson_dir(args.routes)
    rep = evaluate(network, args.seed_train, args.seed_test, window_s=args.window)
    md = rep.to_markdown(args.seed_train, args.seed_test)
    if args.out:
        Path(args.out).write_text(md, encoding="utf-8")
        print(f"wrote {args.out}")
    print(md)


if __name__ == "__main__":
    main()
