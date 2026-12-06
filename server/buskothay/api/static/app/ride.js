/* Bus-ride detection for the web app: a JavaScript copy of
 * server/buskothay/ride_features.py and ride_rules.py (and the Android app's
 * RideFeatures.kt / RideDetector.kt). Same features, same thresholds, same order.
 * node --test server/tests/js checks it against ml/test_vectors.json.
 */
'use strict';

const RIDE = (() => {
  const R = 6371008.8;
  const FEATURES = ['mean_speed', 'std_speed', 'p90_speed', 'stopped_share', 'stops_per_km', 'bus_stop_share', 'mean_stop_s', 'accel_std'];
  const STOP_SPEED = 0.7;
  const MIN_STOP_S = 10;
  const NEAR_STOP_M = 50;
  const MAX_STOP_S = 120;

  function haversine(lat1, lon1, lat2, lon2) {
    const p1 = (lat1 * Math.PI) / 180;
    const p2 = (lat2 * Math.PI) / 180;
    const dp = p2 - p1;
    const dl = ((lon2 - lon1) * Math.PI) / 180;
    const a = Math.sin(dp / 2) ** 2 + Math.cos(p1) * Math.cos(p2) * Math.sin(dl / 2) ** 2;
    return 2 * R * Math.asin(Math.min(1, Math.sqrt(a)));
  }

  function std(v) {
    if (v.length < 2) return 0;
    const m = v.reduce((a, b) => a + b, 0) / v.length;
    return Math.sqrt(v.reduce((a, b) => a + (b - m) ** 2, 0) / v.length);
  }

  /** fixes: [{ts (s), lat, lon, speed|null}], busStops: [[lat, lon]] */
  function computeFeatures(fixes, busStops) {
    if (fixes.length < 2) return [0, 0, 0, 1, 0, 0.5, 0, 0];
    const speeds = [];
    let distance = 0;
    fixes.forEach((f, i) => {
      let step = 0;
      if (i > 0) {
        const p = fixes[i - 1];
        step = haversine(p.lat, p.lon, f.lat, f.lon);
        distance += step;
      }
      if (f.speed !== null && f.speed !== undefined) speeds.push(Math.max(f.speed, 0));
      else if (i > 0 && f.ts > fixes[i - 1].ts) speeds.push(step / (f.ts - fixes[i - 1].ts));
      else speeds.push(0);
    });
    const mean = speeds.reduce((a, b) => a + b, 0) / speeds.length;
    const ordered = speeds.slice().sort((a, b) => a - b);
    const p90 = ordered[Math.floor(0.9 * (ordered.length - 1))];
    const stoppedShare = speeds.filter((v) => v < STOP_SPEED).length / speeds.length;

    const stops = [];
    let runStart = -1;
    for (let i = 0; i <= fixes.length; i++) {
      const stopped = i < fixes.length && speeds[i] < STOP_SPEED;
      if (stopped && runStart < 0) runStart = i;
      else if (!stopped && runStart >= 0) {
        const run = fixes.slice(runStart, i);
        const duration = run[run.length - 1].ts - run[0].ts;
        if (duration >= MIN_STOP_S) {
          stops.push({
            duration: Math.min(duration, MAX_STOP_S),
            lat: run.reduce((a, f) => a + f.lat, 0) / run.length,
            lon: run.reduce((a, f) => a + f.lon, 0) / run.length,
          });
        }
        runStart = -1;
      }
    }
    const km = Math.max(distance / 1000, 0.2);
    let busStopShare = 0.5;
    let meanStop = 0;
    if (stops.length) {
      const at = stops.filter((s) => busStops.some(([lat, lon]) => haversine(s.lat, s.lon, lat, lon) <= NEAR_STOP_M)).length;
      busStopShare = at / stops.length;
      meanStop = stops.reduce((a, s) => a + s.duration, 0) / stops.length;
    }
    const accels = [];
    for (let i = 1; i < fixes.length; i++) {
      const dt = fixes[i].ts - fixes[i - 1].ts;
      if (dt > 0) accels.push((speeds[i] - speeds[i - 1]) / dt);
    }
    return [mean, std(speeds), p90, stoppedShare, stops.length / km, busStopShare, meanStop, std(accels)];
  }

  function classifier(model) {
    if (JSON.stringify(model.features) !== JSON.stringify(FEATURES)) throw new Error('model features do not match');
    return {
      threshold: model.threshold ?? 0.7,
      windowS: model.window_s ?? 300,
      votes: model.votes ?? 6,
      probability(x) {
        let z = model.bias;
        x.forEach((v, i) => {
          const s = model.scale[i] > 0 ? model.scale[i] : 1;
          z += (model.weights[i] * (v - model.mean[i])) / s;
        });
        z = Math.max(-30, Math.min(30, z));
        return 1 / (1 + Math.exp(-z));
      },
    };
  }

  /** Distance in metres from a point to a polyline of [lat, lon], using a local flat projection. */
  function lineDistance(line, lat, lon) {
    const ky = (Math.PI / 180) * R;
    const kx = ky * Math.cos((23.78 * Math.PI) / 180);
    const x = (lon - 90.4) * kx;
    const y = (lat - 23.78) * ky;
    let best = Infinity;
    for (let i = 0; i < line.length - 1; i++) {
      const ax = (line[i][1] - 90.4) * kx;
      const ay = (line[i][0] - 23.78) * ky;
      const dx = (line[i + 1][1] - 90.4) * kx - ax;
      const dy = (line[i + 1][0] - 23.78) * ky - ay;
      const l2 = dx * dx + dy * dy;
      const t = l2 > 0 ? Math.max(0, Math.min(1, ((x - ax) * dx + (y - ay) * dy) / l2)) : 0;
      best = Math.min(best, Math.hypot(ax + t * dx - x, ay + t * dy - y));
    }
    return best;
  }

  const DEFAULTS = {
    nearRouteM: 40, vehicleSpeed: 3, walkingAverage: 1.8, confirmAfterS: 120, confirmMinDistanceM: 300,
    candidateOffRouteS: 30, endOffRouteS: 90, endStillS: 600, stillSpeed: 0.7, maxAccuracyM: 50,
  };

  /** lines: [[[lat, lon], ...]], busStops: [[lat, lon]], clf: classifier() or null (rules only). */
  function detector(lines, busStops, clf, params) {
    const p = Object.assign({}, DEFAULTS, params || {});
    const st = { state: 'IDLE', last: null, candStart: 0, candDist: 0, lastNear: 0, lastMoving: 0, window: [], votes: 0, probability: null };

    function agrees() {
      if (!clf) return true;
      const prob = clf.probability(computeFeatures(st.window, busStops));
      st.probability = prob;
      st.votes = prob >= clf.threshold ? st.votes + 1 : 0;
      return st.votes >= clf.votes;
    }

    function onFix(ts, lat, lon, accuracy, speed) {
      if (accuracy > p.maxAccuracyM) return st.state;
      const prev = st.last;
      if (prev && ts <= prev.ts) return st.state;
      const step = prev ? haversine(prev.lat, prev.lon, lat, lon) : 0;
      const dt = prev ? ts - prev.ts : 0;
      const v = speed !== null && speed !== undefined ? speed : dt > 0 ? step / dt : 0;
      st.last = { ts, lat, lon };
      const tolerance = p.nearRouteM + Math.min(accuracy, 30);
      const near = lines.some((l) => lineDistance(l, lat, lon) <= tolerance);
      if (near) st.lastNear = ts;
      if (v >= p.stillSpeed) st.lastMoving = ts;
      if (clf && st.state !== 'RIDING') {
        st.window.push({ ts, lat, lon, speed: speed ?? null });
        while (st.window.length && ts - st.window[0].ts > clf.windowS) st.window.shift();
      }
      if (st.state === 'IDLE') {
        if (near && v >= p.vehicleSpeed) {
          st.state = 'CANDIDATE';
          st.candStart = ts;
          st.candDist = 0;
          st.lastMoving = ts;
        }
      } else if (st.state === 'CANDIDATE') {
        if (near) st.candDist += step;
        const elapsed = ts - st.candStart;
        const avg = elapsed > 0 ? st.candDist / elapsed : 0;
        if (ts - st.lastNear > p.candidateOffRouteS) st.state = 'IDLE';
        else if (elapsed >= p.confirmAfterS && avg < p.walkingAverage) st.state = 'IDLE';
        else if (elapsed >= p.confirmAfterS && st.candDist >= p.confirmMinDistanceM && agrees()) st.state = 'RIDING';
      } else if (ts - st.lastNear > p.endOffRouteS || ts - st.lastMoving > p.endStillS) {
        st.state = 'IDLE';
      }
      if (st.state === 'IDLE') {
        st.window = [];
        st.votes = 0;
      }
      return st.state;
    }

    return { onFix, get state() { return st.state; }, get probability() { return st.probability; } };
  }

  return { FEATURES, haversine, computeFeatures, classifier, detector, lineDistance };
})();

if (typeof module !== 'undefined') module.exports = RIDE;
