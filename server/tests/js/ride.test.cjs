// Run: node --test server/tests/js/ride.test.cjs
// The web app's ride detection must match Python and Kotlin exactly.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const RIDE = require('../../buskothay/api/static/app/ride.js');

const root = path.resolve(__dirname, '../../..');
const vectors = JSON.parse(fs.readFileSync(path.join(root, 'ml/test_vectors.json'), 'utf8'));
const model = JSON.parse(fs.readFileSync(path.join(root, 'ml/ride_model.json'), 'utf8'));

test('features and probabilities match the Python test vectors', () => {
  const clf = RIDE.classifier(model);
  assert.ok(vectors.cases.length > 0);
  for (const c of vectors.cases) {
    const fixes = c.fixes.map(([ts, lat, lon, speed]) => ({ ts, lat, lon, speed }));
    const got = RIDE.computeFeatures(fixes, vectors.bus_stops);
    got.forEach((v, i) => {
      const e = c.features[i];
      assert.ok(Math.abs(v - e) <= 1e-9 * Math.max(1, Math.abs(e)), `${c.label} ${RIDE.FEATURES[i]}: ${v} vs ${e}`);
    });
    assert.ok(Math.abs(clf.probability(got) - c.probability) < 1e-9);
  }
});

test('rules: a stop-and-go bus ride is detected after about 2 minutes', () => {
  const road = [[23.75, 90.37], [23.75, 90.415]];
  const det = RIDE.detector([road], [], null);
  const degPerM = 1 / (111195 * Math.cos((23.75 * Math.PI) / 180));
  let x = 100;
  let at = null;
  for (let t = 0; t <= 300; t += 5) {
    const moving = t % 60 < 40;
    if (moving) x += 35;
    if (det.onFix(t, 23.75, 90.37 + x * degPerM, 10, moving ? 7 : 0) === 'RIDING' && at === null) at = t;
  }
  assert.ok(at !== null && at >= 120 && at <= 180, `detected at ${at}`);
});

test('rules: walking along a bus road is not a ride', () => {
  const road = [[23.75, 90.37], [23.75, 90.415]];
  const det = RIDE.detector([road], [], null);
  const degPerM = 1 / (111195 * Math.cos((23.75 * Math.PI) / 180));
  for (let t = 0; t <= 600; t += 5) {
    assert.equal(det.onFix(t, 23.75, 90.37 + 1.3 * t * degPerM, 10, 1.3), 'IDLE');
  }
});

test('a model with the wrong features is refused', () => {
  assert.throws(() => RIDE.classifier(Object.assign({}, model, { features: ['x'] })));
});
