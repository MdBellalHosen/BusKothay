"""Route matching: which route and direction is this phone riding on?

Two kinds of evidence are combined for every route variant (route + direction):

* **Where** (emission): how far each GPS fix is from the route's line,
  scored as a Gaussian with a capped cost, so one multipath outlier can only
  shift the odds a little.
* **Which way** (direction): the fixes are projected onto the route and the
  sequence of positions along it is fitted twice, once as never decreasing
  and once as never increasing (isotonic regression, pool-adjacent-violators).
  The direction whose fit leaves the smaller error wins. A bus that is stuck
  in a jam gives no direction evidence either way, instead of random noise.

A bus never changes route mid-trip, so the hidden state is constant over a
trip and the evidence adds up: this is the route-constrained form of hidden
Markov map matching (Newson and Krumm, 2009). It matches only to the known
bus routes, which is all BusKothay needs, and needs no external routing engine.

Routes that share a road stay ambiguous until they split; the result then
lists every candidate so the bus can be shown as "route A or B". A route is
confirmed only after it has led clearly for several fixes in a row and the
phone has moved far enough along it to know the direction.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from .config import MatchingParams
from .routes import RouteNetwork

MAX_HISTORY = 360  # fixes kept per route for direction fitting (30 min at 5 s)


def isotonic_rss(values: list[float]) -> float:
    """Residual sum of squares of the best non-decreasing fit (PAVA)."""
    sums: list[float] = []
    counts: list[int] = []
    for v in values:
        sums.append(v)
        counts.append(1)
        while len(sums) > 1 and sums[-2] * counts[-1] > sums[-1] * counts[-2]:
            s = sums.pop()
            c = counts.pop()
            sums[-1] += s
            counts[-1] += c
    rss = 0.0
    i = 0
    for s, c in zip(sums, counts):
        mean = s / c
        for k in range(i, i + c):
            rss += (values[k] - mean) ** 2
        i += c
    return rss


def median3(values: list[float]) -> list[float]:
    """Running median of 3: removes single-fix spikes, keeps steps."""
    if len(values) < 3:
        return list(values)
    out = [values[0]]
    for i in range(1, len(values) - 1):
        a, b, c = values[i - 1], values[i], values[i + 1]
        out.append(max(min(a, b), min(max(a, b), c)))
    out.append(values[-1])
    return out


@dataclass(slots=True)
class _Track:
    loglik: float = 0.0  # as of the fix numbered ``seen``
    s: float | None = None
    offset: float = math.inf
    seen: int = -1  # number of the last fix this route variant was near
    mark: float = 0.0  # far-cost total when loglik was last updated


@dataclass(frozen=True, slots=True)
class MatchResult:
    on_network: bool
    best: str | None  # variant key, e.g. "A:0"
    probability: float
    confirmed: bool
    candidates: tuple[tuple[str, float], ...]  # (variant key, probability), best first
    positions: dict[str, float]  # distance along each candidate variant, metres
    offset_m: float | None  # distance from the best variant's line
    new_trip: bool
    pings_on_route: int = 0

    @property
    def best_s(self) -> float | None:
        return self.positions.get(self.best) if self.best else None


class DeviceMatcher:
    """Matching state for one phone during one trip."""

    def __init__(self, network: RouteNetwork, params: MatchingParams) -> None:
        self.network = network
        self.p = params
        self.reset()

    def reset(self) -> None:
        # Only route variants that have been near the phone get a track. A
        # variant that is far away costs ``outlier_cost`` per fix; instead of
        # charging every far variant on every fix, the total is kept once
        # (``far_total``) and each track settles its bill when it comes near.
        self.tracks: dict[str, _Track] = {}
        self.along: dict[str, list[float]] = {}
        self.far_total = 0.0
        self.n_fixes = 0
        self.last_t: float | None = None
        self.n_on = 0
        self.off_count = 0
        self.streak_key: str | None = None
        self.streak = 0
        self.confirmed_key: str | None = None

    # ---------------------------------------------------------------- helpers
    def _direction_evidence(self, route_id: str) -> tuple[float, float, float]:
        """(log-lik direction 0, log-lik direction 1, distance moved along the route)."""
        u = self.along.get(route_id, [])
        if len(u) < 3:
            return 0.0, 0.0, 0.0
        sm = median3(u)
        var2 = 2.0 * self.p.gps_sigma_m**2
        ll0 = -isotonic_rss(sm) / var2
        ll1 = -isotonic_rss([-x for x in sm]) / var2
        top = max(ll0, ll1)
        return ll0 - top, ll1 - top, abs(sm[-1] - sm[0])

    # ----------------------------------------------------------------- update
    def update(
        self,
        t: float,
        x: float,
        y: float,
        accuracy_m: float,
        route_hint: str | None = None,
    ) -> MatchResult:
        """Add one fix. ``route_hint`` is the route the rider says they are on."""
        p = self.p
        new_trip = self.last_t is None or self.n_on == 0
        if self.last_t is not None and t - self.last_t > p.trip_gap_s:
            self.reset()
            new_trip = True
        dt = None if self.last_t is None else max(t - self.last_t, 0.0)

        sigma = max(accuracy_m, p.gps_sigma_m)
        far_before = self.far_total
        self.far_total += p.outlier_cost
        fix_no = self.n_fixes
        self.n_fixes += 1
        min_offset = math.inf
        near: list[str] = []
        for route_id in self.network.routes_near_xy(x, y):
            for variant in self.network.routes[route_id].variants:
                if variant.bbox_distance(x, y) > p.emission_cap_m:
                    continue
                key = variant.key
                tr = self.tracks.get(key)
                if tr is None:
                    tr = self.tracks[key] = _Track()
                continuing = tr.seen == fix_no - 1 and tr.s is not None and dt is not None
                if continuing:
                    proj = variant.project(
                        x,
                        y,
                        s_min=tr.s - p.window_margin_m,  # type: ignore[operator]
                        s_max=tr.s + p.max_bus_speed_mps * dt + p.window_margin_m,  # type: ignore[operator]
                    )
                else:
                    proj = variant.project(x, y, max_dist=p.emission_cap_m)
                d = proj.offset
                if d > p.emission_cap_m:
                    continue  # stays "far"; its bill is settled later
                before = tr.loglik - (far_before - tr.mark)
                tr.loglik = before - min(0.5 * (d / sigma) ** 2, p.outlier_cost)
                tr.mark = self.far_total
                tr.seen = fix_no
                tr.s = proj.s
                tr.offset = d
                near.append(key)
                min_offset = min(min_offset, d)
                if variant.direction == 0 and d <= p.outlier_sigmas * sigma:
                    hist = self.along.setdefault(variant.route_id, [])
                    hist.append(proj.s)
                    if len(hist) > MAX_HISTORY:
                        del hist[0]

        self.last_t = t
        if min_offset <= p.max_offset_m:
            self.off_count = 0
            self.n_on += 1
        else:
            self.off_count += 1
            self.streak, self.streak_key, self.confirmed_key = 0, None, None
            if self.off_count >= p.off_network_pings:
                # Left the network (got off, or never was on a known route):
                # forget the trip so the next ride starts clean.
                self.reset()
                self.last_t = t
            return MatchResult(False, None, 0.0, False, (), {}, None, new_trip, self.n_on)

        # Posterior over the variants near the phone. A rider's own word about
        # which bus they are on is a strong prior, but the GPS can still
        # overrule it: a far fix costs at most outlier_cost, so a wrong hint
        # loses after a few fixes off that route.
        direction: dict[str, tuple[float, float, float]] = {}
        scores = []
        for key in near:
            tr = self.tracks[key]
            if tr.offset > p.max_offset_m:
                continue
            v = self.network.variants[key]
            if v.route_id not in direction:
                direction[v.route_id] = self._direction_evidence(v.route_id)
            ll0, ll1, _ = direction[v.route_id]
            score = tr.loglik + (ll0 if v.direction == 0 else ll1)
            if route_hint is not None and v.route_id == route_hint:
                score += p.hint_log_prior
            scores.append((key, score))
        top = max(sc for _, sc in scores)
        weights = [(k, math.exp(sc - top)) for k, sc in scores]
        total = sum(w for _, w in weights)
        probs = sorted(((k, w / total) for k, w in weights), key=lambda kv: kv[1], reverse=True)
        best, p_best = probs[0]

        # Confirmation with hysteresis: lead clearly for a few fixes in a row,
        # and move far enough along the route to know the direction.
        if p_best >= p.confirm_probability:
            self.streak = self.streak + 1 if best == self.streak_key else 1
            self.streak_key = best
        else:
            self.streak, self.streak_key = 0, None
        moved = direction[self.network.variants[best].route_id][2]
        if self.confirmed_key is not None and (best != self.confirmed_key or p_best < p.keep_probability):
            self.confirmed_key = None
        if (
            self.confirmed_key is None
            and self.streak >= p.confirm_streak
            and self.n_on >= p.min_pings_to_confirm
            and moved >= p.min_progress_m
        ):
            self.confirmed_key = best
        confirmed = self.confirmed_key == best

        if confirmed:
            candidates: tuple[tuple[str, float], ...] = ((best, p_best),)
        else:
            candidates = tuple((k, pr) for k, pr in probs if pr >= p.candidate_probability)
        positions = {k: self.tracks[k].s for k, _ in candidates}
        return MatchResult(
            on_network=True,
            best=best,
            probability=p_best,
            confirmed=confirmed,
            candidates=candidates,
            positions=positions,  # type: ignore[arg-type]
            offset_m=self.tracks[best].offset,
            new_trip=new_trip,
            pings_on_route=self.n_on,
        )


@dataclass
class RouteMatcher:
    network: RouteNetwork
    params: MatchingParams = field(default_factory=MatchingParams)
    _devices: dict[str, DeviceMatcher] = field(default_factory=dict)

    def update(
        self,
        device_id: str,
        t: float,
        lat: float,
        lon: float,
        accuracy_m: float,
        route_hint: str | None = None,
    ) -> MatchResult:
        dm = self._devices.get(device_id)
        if dm is None:
            dm = self._devices[device_id] = DeviceMatcher(self.network, self.params)
        x, y = self.network.proj.to_xy(lat, lon)
        if route_hint is not None and route_hint not in self.network.routes:
            route_hint = None
        return dm.update(t, x, y, accuracy_m, route_hint)

    def forget(self, device_id: str) -> None:
        self._devices.pop(device_id, None)

    def expire(self, now: float) -> list[str]:
        gone = [
            d for d, dm in self._devices.items() if dm.last_t is not None and now - dm.last_t > self.params.trip_gap_s
        ]
        for d in gone:
            del self._devices[d]
        return gone

    def __len__(self) -> int:
        return len(self._devices)
