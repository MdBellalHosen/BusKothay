// Run: node --test server/tests/js/admin.test.cjs
const test = require('node:test');
const assert = require('node:assert/strict');
const a = require('../../buskothay/api/static/admin.js');

test('slugify and uniqueId make stop IDs the server accepts', () => {
  assert.equal(a.slugify('Karwan Bazar'), 'karwan-bazar');
  assert.equal(a.slugify('  Mirpur 10 '), 'mirpur-10');
  assert.equal(a.slugify('শাহবাগ'), 'stop'); // non-Latin names need an English name for the ID
  assert.equal(a.uniqueId('farmgate', new Set(['farmgate', 'farmgate-2'])), 'farmgate-3');
  assert.match(a.slugify('A very long stop name that goes on and on and on and on'), /^[a-z0-9-]{1,40}$/);
});

test('nearestSegment finds where to insert a point', () => {
  const pts = [[0, 0], [100, 0], [100, 100]];
  assert.equal(a.nearestSegment(pts, [50, 5]), 0);
  assert.equal(a.nearestSegment(pts, [95, 60]), 1);
});

test('thin keeps the ends and the limit', () => {
  const c = Array.from({ length: 100 }, (_, i) => [i, i]);
  const t = a.thin(c, 25);
  assert.equal(t.length, 25);
  assert.deepEqual(t[0], [0, 0]);
  assert.deepEqual(t[24], [99, 99]);
  assert.equal(a.thin(c.slice(0, 5), 25).length, 5);
});

test('stops are ordered along the line', () => {
  const line = [[90.0, 23.0], [90.1, 23.0], [90.2, 23.0]];
  const stops = [{ id: 'c', lng: 90.2, lat: 23.0 }, { id: 'a', lng: 90.0, lat: 23.0 }, { id: 'b', lng: 90.1, lat: 23.001 }];
  assert.deepEqual(a.stopsInLineOrder(line, stops).map((s) => s.id), ['a', 'b', 'c']);
});

test('feature collection round trip matches the server format', () => {
  const route = {
    id: 'D', name: 'Test', name_bn: 'টেস্ট', color: '#8E24AA', note: '',
    line: [[90.1234567, 23.7], [90.2, 23.8]],
    stops: [{ id: 'one', name: 'One', name_bn: '', lng: 90.1234567, lat: 23.7 }],
  };
  const fc = a.buildFeatureCollection(route);
  assert.equal(fc.type, 'FeatureCollection');
  assert.equal(fc.features[0].properties.kind, 'route');
  assert.deepEqual(fc.features[0].geometry.coordinates[0], [90.123457, 23.7]);
  assert.equal(fc.features[1].properties.kind, 'stop');
  const back = a.parseFeatureCollection(fc);
  assert.equal(back.id, 'D');
  assert.equal(back.name_bn, 'টেস্ট');
  assert.equal(back.stops[0].id, 'one');
});

test('bus companies and spellings survive the round trip', () => {
  const ops = a.textToOperators('Ramjan Paribahan | রমজান পরিবহন\n\n  Second Co  \n');
  assert.deepEqual(ops, [{ name: 'Ramjan Paribahan', name_bn: 'রমজান পরিবহন' }, { name: 'Second Co', name_bn: '' }]);
  assert.equal(a.operatorsToText(ops), 'Ramjan Paribahan | রমজান পরিবহন\nSecond Co');
  const route = {
    id: 'ramjan', name: 'Uttara - Rampura', name_bn: '', color: '#1E88E5', note: '', operators: ops, aliases: ['Romjan'],
    snapped: true, line: [[90.4, 23.8], [90.42, 23.76]], stops: [],
  };
  const fc = a.buildFeatureCollection(route);
  assert.deepEqual(fc.features[0].properties.operators, ops);
  const back = a.parseFeatureCollection(fc);
  assert.deepEqual(back.operators, ops);
  assert.deepEqual(back.aliases, ['Romjan']);
  assert.equal(back.snapped, true);
  // Old files with plain-string operators still load.
  fc.features[0].properties.operators = ['Plain Name'];
  assert.deepEqual(a.parseFeatureCollection(fc).operators, [{ name: 'Plain Name', name_bn: '' }]);
});
