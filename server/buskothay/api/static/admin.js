/* BusKothay admin: live dashboard and route editor.
 * Plain JavaScript, no build step. Map: MapLibre GL JS with free OpenFreeMap tiles.
 * The helpers at the top are pure functions, tested with `node --test server/tests/js/admin.test.cjs`.
 */
'use strict';

// ------------------------------------------------------------------ helpers

function slugify(name) {
  const s = String(name).toLowerCase().normalize('NFKD').replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '');
  return s.slice(0, 40) || 'stop';
}

function uniqueId(base, taken) {
  let id = base;
  let n = 2;
  while (taken.has(id)) id = `${base}-${n++}`;
  return id;
}

/** Index i of the segment (i, i+1) of `points` closest to `p`; points and p are [x, y]. */
function nearestSegment(points, p) {
  let best = -1;
  let bestD = Infinity;
  for (let i = 0; i < points.length - 1; i++) {
    const [ax, ay] = points[i];
    const [bx, by] = points[i + 1];
    const dx = bx - ax;
    const dy = by - ay;
    const l2 = dx * dx + dy * dy;
    const t = l2 > 0 ? Math.max(0, Math.min(1, ((p[0] - ax) * dx + (p[1] - ay) * dy) / l2)) : 0;
    const d = Math.hypot(ax + t * dx - p[0], ay + t * dy - p[1]);
    if (d < bestD) {
      bestD = d;
      best = i;
    }
  }
  return best;
}

/** Keep at most `max` points, evenly spread, always keeping the first and last. */
function thin(coords, max) {
  if (coords.length <= max) return coords.slice();
  const out = [];
  for (let k = 0; k < max; k++) out.push(coords[Math.round((k * (coords.length - 1)) / (max - 1))]);
  return out;
}

/** Order stops along the line by the nearest line point (for snapping). */
function stopsInLineOrder(line, stops) {
  const nearestIndex = (s) => {
    let best = 0;
    let bestD = Infinity;
    line.forEach(([lng, lat], i) => {
      const d = (lng - s.lng) ** 2 + (lat - s.lat) ** 2;
      if (d < bestD) {
        bestD = d;
        best = i;
      }
    });
    return best;
  };
  return stops.map((s) => ({ s, i: nearestIndex(s) })).sort((a, b) => a.i - b.i).map((x) => x.s);
}

function buildFeatureCollection(route) {
  const features = [
    {
      type: 'Feature',
      properties: {
        kind: 'route',
        id: route.id,
        name: route.name,
        name_bn: route.name_bn,
        color: route.color,
        operators: (route.operators || []).filter((o) => o.name),
        aliases: route.aliases || [],
        snapped: !!route.snapped,
        info: route.info || '',
        note: route.note || '',
      },
      geometry: { type: 'LineString', coordinates: route.line.map(([lng, lat]) => [round6(lng), round6(lat)]) },
    },
  ];
  for (const s of route.stops) {
    features.push({
      type: 'Feature',
      properties: { kind: 'stop', id: s.id, name: s.name, name_bn: s.name_bn || '' },
      geometry: { type: 'Point', coordinates: [round6(s.lng), round6(s.lat)] },
    });
  }
  return { type: 'FeatureCollection', features };
}

function parseFeatureCollection(fc) {
  const route = {
    id: '', name: '', name_bn: '', color: '#1E88E5', note: '', operators: [], aliases: [], snapped: false, line: [], stops: [],
  };
  for (const f of fc.features || []) {
    const p = f.properties || {};
    if (p.kind === 'route') {
      Object.assign(route, {
        id: p.id,
        name: p.name || '',
        name_bn: p.name_bn || '',
        color: p.color || '#1E88E5',
        note: p.note || '',
        operators: (p.operators || []).map((o) => (typeof o === 'string' ? { name: o, name_bn: '' } : { name: o.name || '', name_bn: o.name_bn || '' })),
        aliases: p.aliases || [],
        snapped: !!p.snapped,
        info: p.info || '',
        line: f.geometry.coordinates.map((c) => [c[0], c[1]]),
      });
    } else if (p.kind === 'stop') {
      const [lng, lat] = f.geometry.coordinates;
      route.stops.push({ id: p.id, name: p.name || p.id, name_bn: p.name_bn || '', lng, lat });
    }
  }
  return route;
}

// "Ramjan Paribahan | রমজান পরিবহন" per line <-> [{name, name_bn}]
function operatorsToText(ops) {
  return (ops || []).map((o) => (o.name_bn ? `${o.name} | ${o.name_bn}` : o.name)).join('\n');
}

function textToOperators(text) {
  return String(text).split('\n').map((line) => {
    const [name, nameBn] = line.split('|').map((x) => x.trim());
    return { name: name || '', name_bn: nameBn || '' };
  }).filter((o) => o.name);
}

function round6(x) {
  return Math.round(x * 1e6) / 1e6;
}

if (typeof module !== 'undefined') {
  module.exports = {
    slugify, uniqueId, nearestSegment, thin, stopsInLineOrder, buildFeatureCollection, parseFeatureCollection,
    operatorsToText, textToOperators,
  };
}

// ------------------------------------------------------------------ browser app

if (typeof window !== 'undefined') {
  const STYLE = 'https://tiles.openfreemap.org/styles/liberty';
  const OSRM = 'https://router.project-osrm.org/route/v1/driving/';
  const $ = (id) => document.getElementById(id);
  const store = {
    get: (k) => { try { return localStorage.getItem(k); } catch { return null; } },
    set: (k, v) => { try { localStorage.setItem(k, v); } catch { /* private mode */ } },
  };

  const app = {
    token: store.get('bk_admin_token') || '',
    routes: [],
    editing: null,
    original: null,
    mode: 'move',
    drag: null,
    liveTimer: null,
  };

  const map = new maplibregl.Map({ container: 'map', style: STYLE, center: [90.4, 23.78], zoom: 11.5 });
  map.addControl(new maplibregl.NavigationControl({ showCompass: false }));

  async function api(path, options = {}) {
    const headers = Object.assign({}, options.headers || {});
    if (app.token) headers['X-Admin-Token'] = app.token;
    const res = await fetch(path, Object.assign({}, options, { headers }));
    const text = await res.text();
    let data = null;
    try { data = text ? JSON.parse(text) : null; } catch { data = text; }
    if (!res.ok) throw new Error((data && data.detail) || `HTTP ${res.status}`);
    return data;
  }

  function message(text, ok) {
    const el = $('msg');
    el.textContent = text;
    el.className = ok ? 'ok' : 'err';
  }

  // ---------------------------------------------------------------- layers
  const empty = { type: 'FeatureCollection', features: [] };
  function setData(id, data) {
    const src = map.getSource(id);
    if (src) src.setData(data);
  }

  function addLayers() {
    for (const id of ['all-routes', 'buses', 'edit-line', 'edit-vertices', 'edit-stops']) {
      map.addSource(id, { type: 'geojson', data: empty });
    }
    map.addLayer({ id: 'all-routes-line', type: 'line', source: 'all-routes',
      paint: { 'line-color': ['get', 'color'], 'line-width': 4, 'line-opacity': 0.55 },
      layout: { 'line-cap': 'round', 'line-join': 'round' } });
    map.addLayer({ id: 'buses-layer', type: 'circle', source: 'buses',
      paint: { 'circle-radius': 8, 'circle-color': ['get', 'color'], 'circle-opacity': ['get', 'opacity'],
        'circle-stroke-color': '#fff', 'circle-stroke-width': 2 } });
    map.addLayer({ id: 'edit-line-layer', type: 'line', source: 'edit-line',
      paint: { 'line-color': ['get', 'color'], 'line-width': 5 },
      layout: { 'line-cap': 'round', 'line-join': 'round' } });
    map.addLayer({ id: 'edit-vertex-layer', type: 'circle', source: 'edit-vertices',
      paint: { 'circle-radius': 5, 'circle-color': '#fff', 'circle-stroke-color': '#333', 'circle-stroke-width': 1.5 } });
    map.addLayer({ id: 'edit-stop-layer', type: 'circle', source: 'edit-stops',
      paint: { 'circle-radius': 7, 'circle-color': '#F9A825', 'circle-stroke-color': '#fff', 'circle-stroke-width': 2 } });
    map.addLayer({ id: 'edit-stop-label', type: 'symbol', source: 'edit-stops',
      layout: { 'text-field': ['get', 'name'], 'text-font': ['Noto Sans Regular'], 'text-size': 12,
        'text-offset': [0, 1.3], 'text-anchor': 'top' },
      paint: { 'text-halo-color': '#fff', 'text-halo-width': 1.5 } });
  }

  // ---------------------------------------------------------------- routes list
  async function loadRoutes() {
    app.routes = await api('/routes');
    const details = await Promise.all(app.routes.map((r) => api(`/routes/${encodeURIComponent(r.id)}`)));
    setData('all-routes', {
      type: 'FeatureCollection',
      features: details.map((d) => ({ type: 'Feature', properties: { color: d.color }, geometry: d.geometry })),
    });
    const sel = $('route-select');
    sel.innerHTML = '';
    for (const r of app.routes) {
      const o = document.createElement('option');
      o.value = r.id;
      o.textContent = `${r.id} · ${r.name}`;
      sel.appendChild(o);
    }
  }

  // ---------------------------------------------------------------- live tab
  async function refreshLive() {
    try {
      const stats = await api('/admin/stats');
      const c = stats.counters || {};
      $('c-buses').textContent = stats.buses;
      $('c-devices').textContent = stats.active_devices;
      $('c-accepted').textContent = c.accepted || 0;
      const drops = Object.entries(c).filter(([k]) => k.startsWith('dropped_'));
      $('c-dropped').textContent = drops.reduce((a, [, v]) => a + v, 0);
      $('drops').innerHTML = drops.length
        ? drops.map(([k, v]) => `<tr><td>${k.replace('dropped_', '')}</td><td>${v}</td></tr>`).join('')
        : '<tr><td class="hint">none</td></tr>';

      const features = [];
      const rows = [];
      // One request for the whole city (there are a few hundred routes).
      const all = (await api('/buses')).buses;
      const byRoute = new Map(app.routes.map((r) => [r.id, { r, n: 0, confirmed: 0 }]));
      for (const b of all) {
        const g = byRoute.get(b.route_id);
        const color = g ? g.r.color : '#1E88E5';
        if (g) { g.n++; if (b.confirmed) g.confirmed++; }
        features.push({
          type: 'Feature',
          properties: { color: b.confirmed ? color : '#9E9E9E', opacity: b.age_s > 30 ? 0.45 : 1 },
          geometry: { type: 'Point', coordinates: [b.lon, b.lat] },
        });
      }
      for (const { r, n, confirmed } of [...byRoute.values()].filter((g) => g.n).sort((a, b) => b.n - a.n)) {
        rows.push(`<tr><td><span class="dot" style="background:${r.color}"></span>${escapeHtml(r.id)}</td>` +
          `<td>${n} buses</td><td>${confirmed} confirmed</td></tr>`);
      }
      setData('buses', { type: 'FeatureCollection', features });
      $('live-routes').innerHTML = rows.join('');
    } catch (e) {
      $('live-routes').innerHTML = `<tr><td class="hint">${e.message}</td></tr>`;
    }
  }

  async function loadLabelled() {
    try {
      const trips = await api('/labelled-trips');
      if (!trips.length) {
        $('labelled').textContent = 'No labelled trips uploaded yet.';
        return;
      }
      $('labelled').innerHTML = '<table>' + trips.map((t) =>
        `<tr><td>${t.label}</td><td>${escapeHtml(t.bus_name || t.route_id || '')}</td><td>${Math.round(t.duration_s / 60)} min</td>` +
        `<td>${t.stops} stops</td><td><a href="/labelled-trips/${t.id}">download</a></td>` +
        `<td>${t.label === 'bus' ? `<button class="btn" data-draft="${escapeHtml(t.id)}" title="Start a new route from this ride">Make route</button>` : ''}</td></tr>`).join('') + '</table>';
      $('labelled').querySelectorAll('[data-draft]').forEach((b) => { b.onclick = () => routeFromTrip(b.dataset.draft); });
    } catch (e) {
      $('labelled').textContent = e.message;
    }
  }

  function showTab(name) {
    for (const t of ['live', 'routes']) {
      $(`tab-${t}`).classList.toggle('on', t === name);
      $(`panel-${t}`).classList.toggle('on', t === name);
    }
    clearInterval(app.liveTimer);
    if (name === 'live') {
      map.setLayoutProperty('buses-layer', 'visibility', 'visible');
      refreshLive();
      loadLabelled();
      app.liveTimer = setInterval(refreshLive, 3000);
      setEditing(null);
    } else {
      map.setLayoutProperty('buses-layer', 'visibility', 'none');
      if (!app.editing && app.routes.length) loadForEdit(app.routes[0].id);
    }
  }

  // ---------------------------------------------------------------- editor
  function setEditing(route) {
    app.editing = route;
    $('editor').style.display = route ? 'block' : 'none';
    render();
  }

  async function loadForEdit(id) {
    const fc = await api(`/admin/routes/${encodeURIComponent(id)}/geojson`);
    const route = parseFeatureCollection(fc);
    app.original = JSON.stringify(route);
    $('route-select').value = id;
    setEditing(route);
    fillForm();
    fitTo(route.line);
    $('msg').className = '';
  }

  async function routeFromTrip(tripId) {
    try {
      const fc = await api(`/admin/labelled-trips/${encodeURIComponent(tripId)}/route-draft`);
      const route = parseFeatureCollection(fc);
      route.id = uniqueId(route.id, new Set(app.routes.map((r) => r.id)));
      route.isNew = true;
      app.original = JSON.stringify(route);
      showTab('routes');
      setEditing(route);
      fillForm();
      fitTo(route.line);
      message('Draft route from the recorded ride. Rename the stops, fix the company name, snap to roads if needed, then save.', true);
    } catch (e) {
      message(`Could not make a route: ${e.message}`, false);
      showTab('routes');
    }
  }

  function newRoute() {
    const taken = new Set(app.routes.map((r) => r.id));
    const id = uniqueId('D', taken);
    const route = {
      id, name: '', name_bn: '', color: '#8E24AA', note: '', operators: [], aliases: [], snapped: false, line: [], stops: [], isNew: true,
    };
    app.original = JSON.stringify(route);
    setEditing(route);
    fillForm();
    setMode('add-point');
    message('New route: click on the map to draw the line, then add stops. Save when done.', true);
  }

  function fillForm() {
    const r = app.editing;
    $('f-id').value = r.id;
    $('f-id').disabled = !r.isNew;
    $('f-name').value = r.name;
    $('f-name-bn').value = r.name_bn;
    $('f-operators').value = operatorsToText(r.operators);
    $('f-aliases').value = (r.aliases || []).join(', ');
    $('f-color').value = /^#[0-9a-fA-F]{6}$/.test(r.color) ? r.color : '#1E88E5';
    $('delete-route').style.display = r.isNew ? 'none' : '';
  }

  function render() {
    const r = app.editing;
    if (!r) {
      for (const id of ['edit-line', 'edit-vertices', 'edit-stops']) setData(id, empty);
      return;
    }
    setData('edit-line', r.line.length >= 2
      ? { type: 'Feature', properties: { color: r.color }, geometry: { type: 'LineString', coordinates: r.line } }
      : empty);
    setData('edit-vertices', { type: 'FeatureCollection', features: r.line.map((c, i) => (
      { type: 'Feature', properties: { i }, geometry: { type: 'Point', coordinates: c } })) });
    setData('edit-stops', { type: 'FeatureCollection', features: r.stops.map((s, i) => (
      { type: 'Feature', properties: { i, name: s.name }, geometry: { type: 'Point', coordinates: [s.lng, s.lat] } })) });
    $('line-info').textContent = `${r.line.length} line points · ${r.stops.length} stops`;
    renderStops();
  }

  function renderStops() {
    const box = $('stops');
    box.innerHTML = '';
    app.editing.stops.forEach((s, i) => {
      const div = document.createElement('div');
      div.className = 'stop';
      div.innerHTML = `<div class="head"><span>${i + 1}. ${escapeHtml(s.name)}</span>` +
        `<button class="btn danger" data-del="${i}">Remove</button></div>` +
        `<div class="row"><div><label>ID</label><input data-k="id" value="${escapeHtml(s.id)}"></div>` +
        `<div><label>Name</label><input data-k="name" value="${escapeHtml(s.name)}"></div></div>` +
        `<label>Name (Bangla)</label><input data-k="name_bn" value="${escapeHtml(s.name_bn || '')}">`;
      div.querySelector('.head span').onclick = () => map.flyTo({ center: [s.lng, s.lat], zoom: 16 });
      div.querySelector('[data-del]').onclick = () => { app.editing.stops.splice(i, 1); render(); };
      div.querySelectorAll('input').forEach((inp) => {
        inp.onchange = () => { s[inp.dataset.k] = inp.value.trim(); render(); };
      });
      box.appendChild(div);
    });
  }

  function escapeHtml(t) {
    return String(t).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }

  function fitTo(line) {
    if (line.length < 2) return;
    const b = new maplibregl.LngLatBounds(line[0], line[0]);
    line.forEach((c) => b.extend(c));
    map.fitBounds(b, { padding: 60, duration: 500 });
  }

  function setMode(mode) {
    app.mode = mode;
    document.querySelectorAll('[data-mode]').forEach((b) => b.classList.toggle('on', b.dataset.mode === mode));
    map.getCanvas().style.cursor = mode === 'move' ? '' : 'crosshair';
  }

  function onMapClick(e) {
    const r = app.editing;
    if (!r || app.drag) return;
    const pt = [e.lngLat.lng, e.lngLat.lat];
    if (app.mode === 'add-point') {
      r.line.push(pt);
    } else if (app.mode === 'insert-point') {
      if (r.line.length < 2) {
        r.line.push(pt);
      } else {
        const screen = r.line.map((c) => { const p = map.project(c); return [p.x, p.y]; });
        const i = nearestSegment(screen, [e.point.x, e.point.y]);
        r.line.splice(i + 1, 0, pt);
      }
    } else if (app.mode === 'add-stop') {
      const name = window.prompt('Stop name (English)');
      if (!name) return;
      const nameBn = window.prompt('Stop name (Bangla, optional)') || '';
      const taken = new Set(r.stops.map((s) => s.id));
      r.stops.push({ id: uniqueId(slugify(name), taken), name: name.trim(), name_bn: nameBn.trim(), lng: pt[0], lat: pt[1] });
      r.stops = stopsInLineOrder(r.line, r.stops);
    } else if (app.mode === 'delete') {
      const hit = map.queryRenderedFeatures(e.point, { layers: ['edit-stop-layer', 'edit-vertex-layer'] })[0];
      if (!hit) return;
      if (hit.layer.id === 'edit-stop-layer') r.stops.splice(hit.properties.i, 1);
      else r.line.splice(hit.properties.i, 1);
    } else {
      return;
    }
    render();
  }

  function startDrag(kind) {
    return (e) => {
      if (app.mode !== 'move' || !app.editing) return;
      e.preventDefault();
      app.drag = { kind, i: e.features[0].properties.i };
      map.dragPan.disable();
      map.getCanvas().style.cursor = 'grabbing';
    };
  }

  function onMove(e) {
    if (!app.drag) return;
    const r = app.editing;
    const c = [e.lngLat.lng, e.lngLat.lat];
    if (app.drag.kind === 'vertex') r.line[app.drag.i] = c;
    else Object.assign(r.stops[app.drag.i], { lng: c[0], lat: c[1] });
    render();
  }

  function endDrag() {
    if (!app.drag) return;
    if (app.drag.kind === 'stop') app.editing.stops = stopsInLineOrder(app.editing.line, app.editing.stops);
    setTimeout(() => { app.drag = null; }, 0); // swallow the click that follows mouseup
    map.dragPan.enable();
    map.getCanvas().style.cursor = '';
    render();
  }

  async function snapToRoads() {
    const r = app.editing;
    const waypoints = r.stops.length >= 2 ? stopsInLineOrder(r.line, r.stops).map((s) => [s.lng, s.lat]) : r.line;
    if (waypoints.length < 2) {
      message('Add at least 2 stops (or line points) first.', false);
      return;
    }
    if (!window.confirm('Follow real roads between the stops, using the free OSRM demo server? You can still edit afterwards.')) return;
    const coords = thin(waypoints, 25).map(([lng, lat]) => `${lng.toFixed(6)},${lat.toFixed(6)}`).join(';');
    try {
      const res = await fetch(`${OSRM}${coords}?overview=full&geometries=geojson`);
      const data = await res.json();
      if (data.code !== 'Ok') throw new Error(data.message || data.code);
      r.line = data.routes[0].geometry.coordinates;
      r.snapped = true;
      render();
      message(`Snapped: ${r.line.length} points, ${(data.routes[0].distance / 1000).toFixed(1)} km. Check it, then save.`, true);
    } catch (e) {
      message(`Snap failed: ${e.message}`, false);
    }
  }

  async function save() {
    const r = app.editing;
    r.id = $('f-id').value.trim();
    r.name = $('f-name').value.trim();
    r.name_bn = $('f-name-bn').value.trim();
    r.operators = textToOperators($('f-operators').value);
    r.aliases = $('f-aliases').value.split(',').map((a) => a.trim()).filter(Boolean);
    r.color = $('f-color').value;
    const body = JSON.stringify(buildFeatureCollection(r));
    try {
      if (r.isNew) {
        await api('/admin/routes', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body });
      } else {
        await api(`/admin/routes/${encodeURIComponent(r.id)}`, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body });
      }
      r.isNew = false;
      app.original = JSON.stringify(r);
      await loadRoutes();
      $('route-select').value = r.id;
      fillForm();
      message('Saved. The server reloaded the routes (live buses restart).', true);
    } catch (e) {
      message(`Not saved: ${e.message}`, false);
    }
  }

  async function deleteRoute() {
    const r = app.editing;
    if (!window.confirm(`Delete route ${r.id}? This removes its file from data/routes.`)) return;
    try {
      await api(`/admin/routes/${encodeURIComponent(r.id)}`, { method: 'DELETE' });
      await loadRoutes();
      if (app.routes.length) await loadForEdit(app.routes[0].id);
    } catch (e) {
      message(`Not deleted: ${e.message}`, false);
    }
  }

  async function checkToken() {
    app.token = $('token').value.trim();
    store.set('bk_admin_token', app.token);
    try {
      await api('/admin/login', { method: 'POST' });
      $('token-state').textContent = 'Token OK: you can edit routes.';
    } catch (e) {
      $('token-state').textContent = `Token not accepted: ${e.message}`;
    }
  }

  // ---------------------------------------------------------------- wiring
  $('token').value = app.token;
  $('token-check').onclick = checkToken;
  $('tab-live').onclick = () => showTab('live');
  $('tab-routes').onclick = () => showTab('routes');
  $('route-select').onchange = (e) => loadForEdit(e.target.value);
  $('new-route').onclick = newRoute;
  document.querySelectorAll('[data-mode]').forEach((b) => { b.onclick = () => setMode(b.dataset.mode); });
  $('reverse').onclick = () => { app.editing.line.reverse(); app.editing.stops = stopsInLineOrder(app.editing.line, app.editing.stops); render(); };
  $('snap').onclick = snapToRoads;
  $('discard').onclick = () => { setEditing(JSON.parse(app.original)); fillForm(); };
  $('save').onclick = save;
  $('delete-route').onclick = deleteRoute;
  $('f-color').oninput = (e) => { if (app.editing) { app.editing.color = e.target.value; render(); } };
  $('f-name').oninput = (e) => { if (app.editing) app.editing.name = e.target.value; };

  map.on('load', async () => {
    addLayers();
    map.on('click', onMapClick);
    map.on('mousedown', 'edit-vertex-layer', startDrag('vertex'));
    map.on('mousedown', 'edit-stop-layer', startDrag('stop'));
    map.on('mousemove', onMove);
    map.on('mouseup', endDrag);
    try {
      await loadRoutes();
    } catch (e) {
      $('live-routes').innerHTML = `<tr><td class="hint">${e.message}</td></tr>`;
    }
    showTab('live');
  });
  window.addEventListener('beforeunload', (e) => {
    if (app.editing && JSON.stringify(app.editing) !== app.original) e.preventDefault();
  });
}
