/* BusKothay web app: live buses, arrival times and ride sharing in the browser.
 * Works on a computer and on a phone; on a phone it can be added to the home screen.
 */
'use strict';

(() => {
  const STYLE = 'https://tiles.openfreemap.org/styles/liberty';
  const $ = (id) => document.getElementById(id);
  const store = {
    get: (k) => { try { return localStorage.getItem(k); } catch { return null; } },
    set: (k, v) => { try { localStorage.setItem(k, v); } catch { /* private mode */ } },
  };

  // ---------------------------------------------------------------- text (English / Bangla)
  const TEXT = {
    en: {
      title: 'BusKothay', langButton: 'বাংলা', install: 'Install app',
      shareTitle: 'Share my bus rides',
      shareOff: 'Off. You can still see buses.',
      shareWaiting: 'On. Waiting for a bus ride. Keep this page open.',
      shareChecking: 'Checking if you are on a bus…',
      shareRiding: 'Sharing your bus position',
      shareRidingRoute: (r) => `Sharing your bus position · route ${r}`,
      sent: (n) => `${n} positions sent`,
      needHttps: 'Sharing needs a secure (https) link. On a phone, open the tunnel link from the README.',
      noGeo: 'This browser cannot share location.',
      geoDenied: 'Location permission was refused.',
      serverDown: 'Cannot reach the server. Retrying…',
      direction: 'Direction', to: (s) => `To ${s}`,
      arrivals: 'Arrivals', pickStop: 'Pick your stop to see arrival times.',
      arrivingAt: (s) => `Arriving at ${s}`, noBuses: 'No buses on the way right now.',
      now: 'Now', min: (n) => `${n} min`, km: (d) => `${d.toFixed(1)} km away`, uncertain: 'route not confirmed yet',
      live: (n) => `${n} live`,
      cTitle: 'How sharing works',
      c1: 'When your phone notices you are on a bus, it shares its position with other riders.',
      c2: 'Nothing is shared when you are not on a bus.',
      c3: 'Your name and phone number are never sent. A random ID that changes every day is used.',
      c4: 'In a browser, sharing works only while this page is open. Switch it off any time.',
      cYes: 'Share my rides', cNo: 'Not now',
      iosHint: 'On iPhone: Share button → Add to Home Screen.',
      androidHint: 'On Android: browser menu ⋮ → Add to Home screen (or Install app).',
    },
    bn: {
      title: 'বাস কোথায়', langButton: 'English', install: 'অ্যাপ ইনস্টল',
      shareTitle: 'আমার বাস যাত্রা শেয়ার করুন',
      shareOff: 'বন্ধ। আপনি তবুও বাস দেখতে পারবেন।',
      shareWaiting: 'চালু। বাসে ওঠার অপেক্ষায়। পেজটি খোলা রাখুন।',
      shareChecking: 'আপনি বাসে আছেন কিনা দেখা হচ্ছে…',
      shareRiding: 'আপনার বাসের অবস্থান শেয়ার হচ্ছে',
      shareRidingRoute: (r) => `আপনার বাসের অবস্থান শেয়ার হচ্ছে · রুট ${r}`,
      sent: (n) => `${n}টি অবস্থান পাঠানো হয়েছে`,
      needHttps: 'শেয়ার করতে নিরাপদ (https) লিংক লাগবে। ফোনে README-এর টানেল লিংকটি খুলুন।',
      noGeo: 'এই ব্রাউজার লোকেশন শেয়ার করতে পারে না।',
      geoDenied: 'লোকেশনের অনুমতি দেওয়া হয়নি।',
      serverDown: 'সার্ভারে পৌঁছানো যাচ্ছে না। আবার চেষ্টা হচ্ছে…',
      direction: 'দিক', to: (s) => `${s} অভিমুখে`,
      arrivals: 'আসার সময়', pickStop: 'আসার সময় দেখতে আপনার স্টপ বেছে নিন।',
      arrivingAt: (s) => `${s}-এ আসছে`, noBuses: 'এই মুহূর্তে কোনো বাস আসছে না।',
      now: 'এখনই', min: (n) => `${n} মিনিট`, km: (d) => `${d.toFixed(1)} কিমি দূরে`, uncertain: 'রুট এখনো নিশ্চিত নয়',
      live: (n) => `${n}টি লাইভ`,
      cTitle: 'শেয়ার কীভাবে কাজ করে',
      c1: 'আপনার ফোন যখন বুঝবে আপনি বাসে আছেন, তখন অন্য যাত্রীদের সাথে অবস্থান শেয়ার করবে।',
      c2: 'বাসে না থাকলে কিছুই শেয়ার হয় না।',
      c3: 'আপনার নাম বা ফোন নম্বর কখনো পাঠানো হয় না। প্রতিদিন বদলায় এমন একটি র‍্যান্ডম আইডি ব্যবহার হয়।',
      c4: 'ব্রাউজারে পেজটি খোলা থাকলেই শুধু শেয়ার হয়। যেকোনো সময় বন্ধ করতে পারবেন।',
      cYes: 'আমার যাত্রা শেয়ার করুন', cNo: 'এখন না',
      iosHint: 'আইফোনে: Share বাটন → Add to Home Screen।',
      androidHint: 'অ্যান্ড্রয়েডে: ব্রাউজারের মেনু ⋮ → Add to Home screen (বা Install app)।',
    },
  };
  let lang = store.get('bk_lang') || ((navigator.language || '').startsWith('bn') ? 'bn' : 'en');
  const T = () => TEXT[lang];
  const nameOf = (o) => (lang === 'bn' && o.name_bn ? o.name_bn : o.name);

  // ---------------------------------------------------------------- state
  const app = {
    routes: [], details: {}, route: null, direction: 0, stop: null, buses: [], arrivals: null,
    liveSocket: null, arrivalsTimer: null,
    sharing: { on: false, state: 'IDLE', routeId: null, sent: 0, problem: '' },
  };

  function wsUrl(path) {
    return (location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + path;
  }

  async function getJSON(path) {
    const res = await fetch(path, { cache: 'no-store' });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  }

  function banner(text) {
    $('banner').textContent = text || '';
    $('banner').style.display = text ? 'block' : 'none';
  }

  // ---------------------------------------------------------------- map
  const map = new maplibregl.Map({ container: 'map', style: STYLE, center: [90.4, 23.78], zoom: 11.5, attributionControl: { compact: true } });
  map.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'top-left');
  map.addControl(new maplibregl.GeolocateControl({ positionOptions: { enableHighAccuracy: true }, trackUserLocation: true }), 'top-left');
  const empty = { type: 'FeatureCollection', features: [] };
  let mapReady = false;

  map.on('load', () => {
    for (const id of ['route', 'stops', 'selected', 'buses']) map.addSource(id, { type: 'geojson', data: empty });
    map.addLayer({ id: 'route-casing', type: 'line', source: 'route', paint: { 'line-color': '#fff', 'line-width': 9 }, layout: { 'line-cap': 'round', 'line-join': 'round' } });
    map.addLayer({ id: 'route-line', type: 'line', source: 'route', paint: { 'line-color': ['get', 'color'], 'line-width': 5 }, layout: { 'line-cap': 'round', 'line-join': 'round' } });
    map.addLayer({ id: 'stops-layer', type: 'circle', source: 'stops', paint: { 'circle-radius': 5, 'circle-color': '#fff', 'circle-stroke-color': '#444', 'circle-stroke-width': 1.5 } });
    map.addLayer({ id: 'selected-layer', type: 'circle', source: 'selected', paint: { 'circle-radius': 9, 'circle-color': '#f9a825', 'circle-stroke-color': '#fff', 'circle-stroke-width': 2 } });
    map.addLayer({ id: 'buses-layer', type: 'circle', source: 'buses', paint: { 'circle-radius': 10, 'circle-color': ['get', 'color'], 'circle-opacity': ['get', 'opacity'], 'circle-stroke-color': '#fff', 'circle-stroke-width': 3 } });
    map.on('click', 'stops-layer', (e) => {
      const id = e.features[0].properties.id;
      const stop = currentStops().find((s) => s.id === id);
      if (stop) selectStop(stop);
    });
    map.on('mouseenter', 'stops-layer', () => { map.getCanvas().style.cursor = 'pointer'; });
    map.on('mouseleave', 'stops-layer', () => { map.getCanvas().style.cursor = ''; });
    mapReady = true;
    drawRoute();
    drawBuses();
    drawSelected();
  });

  function setData(id, data) {
    if (mapReady && map.getSource(id)) map.getSource(id).setData(data);
  }

  function drawRoute() {
    const d = app.route;
    if (!d) return;
    setData('route', { type: 'Feature', properties: { color: d.color }, geometry: d.geometry });
    setData('stops', { type: 'FeatureCollection', features: (d.stops['0'] || []).map((s) => (
      { type: 'Feature', properties: { id: s.id }, geometry: { type: 'Point', coordinates: [s.lon, s.lat] } })) });
  }

  function drawBuses() {
    const color = app.route ? app.route.color : '#1E88E5';
    setData('buses', { type: 'FeatureCollection', features: app.buses.map((b) => ({
      type: 'Feature',
      properties: { color: b.confirmed ? color : '#9E9E9E', opacity: b.age_s > 30 ? 0.45 : 1 },
      geometry: { type: 'Point', coordinates: [b.lon, b.lat] },
    })) });
    $('live').style.display = app.route ? 'block' : 'none';
    $('live').textContent = T().live(app.buses.length);
  }

  function drawSelected() {
    const s = app.stop;
    setData('selected', s ? { type: 'Feature', properties: {}, geometry: { type: 'Point', coordinates: [s.lon, s.lat] } } : empty);
  }

  function fit(geometry) {
    const c = geometry.coordinates;
    if (!c || c.length < 2) return;
    const b = new maplibregl.LngLatBounds(c[0], c[0]);
    c.forEach((p) => b.extend(p));
    const mobile = window.matchMedia('(max-width: 760px)').matches;
    map.fitBounds(b, { padding: mobile ? 30 : 60, duration: 600 });
  }

  // ---------------------------------------------------------------- routes, stops, arrivals
  function currentStops() {
    return app.route ? app.route.stops[String(app.direction)] || [] : [];
  }

  function renderRoutes() {
    const box = $('routes');
    box.innerHTML = '';
    for (const r of app.routes) {
      const b = document.createElement('button');
      b.className = 'chip' + (app.route && app.route.id === r.id ? ' on' : '');
      b.innerHTML = `<span class="dot" style="background:${r.color}"></span>${r.id} · ${escapeHtml(nameOf(r))}`;
      b.onclick = () => selectRoute(r.id);
      box.appendChild(b);
    }
  }

  function renderDirections() {
    const box = $('directions');
    box.innerHTML = '';
    if (!app.route) return;
    for (const d of app.route.directions) {
      const b = document.createElement('button');
      b.className = 'chip' + (d.direction === app.direction ? ' on' : '');
      const toStop = (app.route.stops[String(d.direction)] || []).slice(-1)[0];
      b.textContent = T().to(toStop ? nameOf(toStop) : d.to || '');
      b.onclick = () => { app.direction = d.direction; renderDirections(); renderStops(); };
      box.appendChild(b);
    }
  }

  function renderStops() {
    const box = $('stops');
    box.innerHTML = '';
    for (const s of currentStops()) {
      const b = document.createElement('button');
      b.className = 'chip' + (app.stop && app.stop.id === s.id ? ' on' : '');
      b.textContent = nameOf(s);
      b.onclick = () => selectStop(s);
      box.appendChild(b);
    }
  }

  function renderArrivals() {
    const t = T();
    $('arr-title').textContent = app.stop ? t.arrivingAt(nameOf(app.stop)) : t.arrivals;
    const box = $('arrivals');
    if (!app.stop) { box.textContent = t.pickStop; return; }
    if (!app.arrivals || !app.arrivals.length) { box.textContent = t.noBuses; return; }
    box.innerHTML = '';
    for (const a of app.arrivals.slice(0, 5)) {
      const r = app.routes.find((x) => x.id === a.route_id) || { color: '#1E88E5', directions: [] };
      const d = app.details[a.route_id];
      const toStop = d ? (d.stops[String(a.direction)] || []).slice(-1)[0] : null;
      const row = document.createElement('div');
      row.className = 'arrival';
      row.innerHTML =
        `<div class="badge" style="background:${a.confirmed ? r.color : '#9E9E9E'}">${escapeHtml(a.route_id)}</div>` +
        `<div class="what"><div>${escapeHtml(toStop ? t.to(nameOf(toStop)) : a.route_id)}</div>` +
        `<div class="muted">${t.km(a.distance_m / 1000)}${a.confirmed ? '' : ' · ' + t.uncertain}</div></div>` +
        `<div class="eta">${a.eta_s < 60 ? t.now : t.min(Math.floor(a.eta_s / 60))}</div>`;
      box.appendChild(row);
    }
  }

  async function selectRoute(id) {
    store.set('bk_route', id);
    app.buses = [];
    app.arrivals = null;
    try {
      app.route = app.details[id] || (app.details[id] = await getJSON(`/routes/${encodeURIComponent(id)}`));
    } catch (e) {
      banner(T().serverDown);
      return;
    }
    banner('');
    const saved = store.get('bk_stop');
    app.stop = currentStops().find((s) => s.id === saved) || null;
    renderRoutes(); renderDirections(); renderStops(); renderArrivals();
    drawRoute(); drawBuses(); drawSelected();
    fit(app.route.geometry);
    connectLive(id);
    if (app.stop) selectStop(app.stop);
  }

  function selectStop(stop) {
    app.stop = stop;
    store.set('bk_stop', stop.id);
    renderStops(); drawSelected(); renderArrivals();
    clearInterval(app.arrivalsTimer);
    const load = async () => {
      try {
        const data = await getJSON(`/stops/${encodeURIComponent(stop.id)}/eta`);
        app.arrivals = data.arrivals;
        renderArrivals();
      } catch { /* keep the last list */ }
    };
    load();
    app.arrivalsTimer = setInterval(load, 10000);
  }

  function connectLive(routeId) {
    if (app.liveSocket) { app.liveSocket.onclose = null; app.liveSocket.close(); }
    const ws = new WebSocket(wsUrl(`/ws/routes/${encodeURIComponent(routeId)}`));
    app.liveSocket = ws;
    ws.onmessage = (ev) => {
      try {
        const snap = JSON.parse(ev.data);
        if (app.route && snap.route_id === app.route.id) { app.buses = snap.buses; drawBuses(); }
      } catch { /* ignore */ }
    };
    ws.onclose = () => { setTimeout(() => { if (app.route && app.route.id === routeId) connectLive(routeId); }, 3000); };
  }

  // ---------------------------------------------------------------- ride sharing
  const share = { watchId: null, socket: null, queue: [], buffer: [], detector: null, wakeLock: null };

  function deviceId() {
    const day = new Date().toISOString().slice(0, 10);
    if (store.get('bk_device_day') === day && store.get('bk_device_id')) return store.get('bk_device_id');
    const id = 'w-' + Array.from(crypto.getRandomValues(new Uint8Array(8)), (b) => b.toString(16).padStart(2, '0')).join('');
    store.set('bk_device_id', id);
    store.set('bk_device_day', day);
    return id;
  }

  function renderShare() {
    const t = T();
    const s = app.sharing;
    $('share-title').textContent = t.shareTitle;
    $('share-toggle').checked = s.on;
    let status = t.shareOff;
    if (s.on) {
      if (s.state === 'CANDIDATE') status = t.shareChecking;
      else if (s.state === 'RIDING') status = s.routeId ? t.shareRidingRoute(s.routeId) : t.shareRiding;
      else status = t.shareWaiting;
      if (s.sent) status += ` · ${t.sent(s.sent)}`;
    }
    $('share-status').textContent = status;
    $('share-problem').textContent = s.problem;
  }

  async function buildDetector() {
    const lines = [];
    const stops = [];
    for (const r of app.routes) {
      const d = app.details[r.id] || (app.details[r.id] = await getJSON(`/routes/${encodeURIComponent(r.id)}`));
      lines.push(d.geometry.coordinates.map(([lon, lat]) => [lat, lon]));
      (d.stops['0'] || []).forEach((s) => stops.push([s.lat, s.lon]));
    }
    let clf = null;
    try { clf = RIDE.classifier(await getJSON('/ride-model')); } catch { clf = null; }
    return RIDE.detector(lines, stops, clf);
  }

  function sendPing(p) {
    share.queue.push(p);
    if (share.queue.length > 240) share.queue.shift();
    flush();
  }

  function flush() {
    const ws = share.socket;
    if (!ws || ws.readyState !== WebSocket.OPEN) return;
    while (share.queue.length) {
      const batch = share.queue.splice(0, 50);
      ws.send(JSON.stringify(batch.length === 1 ? batch[0] : batch));
      app.sharing.sent += batch.length;
    }
    renderShare();
  }

  function openIngest() {
    const ws = new WebSocket(wsUrl('/ws/ingest'));
    share.socket = ws;
    ws.onopen = () => { app.sharing.problem = ''; renderShare(); flush(); };
    ws.onmessage = (ev) => {
      try {
        const acks = [].concat(JSON.parse(ev.data));
        const last = acks[acks.length - 1];
        if (last && last.route_id) { app.sharing.routeId = last.route_id; renderShare(); }
      } catch { /* ignore */ }
    };
    ws.onclose = () => {
      if (!app.sharing.on) return;
      app.sharing.problem = T().serverDown;
      renderShare();
      setTimeout(() => { if (app.sharing.on) openIngest(); }, 3000);
    };
  }

  async function keepAwake() {
    try {
      if ('wakeLock' in navigator && app.sharing.on && document.visibilityState === 'visible') {
        share.wakeLock = await navigator.wakeLock.request('screen');
      }
    } catch { /* not allowed: fine */ }
  }

  function onPosition(pos) {
    const c = pos.coords;
    const ts = pos.timestamp / 1000;
    const before = share.detector.state;
    const after = share.detector.onFix(ts, c.latitude, c.longitude, c.accuracy, c.speed);
    const ping = {
      device_id: deviceId(), ts: Math.round(pos.timestamp), lat: c.latitude, lon: c.longitude,
      accuracy_m: Math.round(c.accuracy * 10) / 10,
    };
    if (c.speed !== null && !Number.isNaN(c.speed)) ping.speed_mps = c.speed;
    if (c.heading !== null && !Number.isNaN(c.heading)) ping.bearing = c.heading;
    if (after === 'CANDIDATE') {
      share.buffer.push(ping);
      if (share.buffer.length > 36) share.buffer.shift();
    } else if (after === 'RIDING') {
      if (before !== 'RIDING') { share.buffer.forEach(sendPing); share.buffer = []; }
      sendPing(ping);
    } else {
      share.buffer = [];
    }
    if (after !== before) {
      app.sharing.state = after;
      if (after === 'IDLE') app.sharing.routeId = null;
      renderShare();
    }
  }

  async function startSharing() {
    if (!window.isSecureContext) { app.sharing.problem = T().needHttps; renderShare(); return; }
    if (!('geolocation' in navigator)) { app.sharing.problem = T().noGeo; renderShare(); return; }
    try {
      share.detector = await buildDetector();
    } catch {
      app.sharing.problem = T().serverDown;
      renderShare();
      return;
    }
    app.sharing = { on: true, state: 'IDLE', routeId: null, sent: 0, problem: '' };
    openIngest();
    share.watchId = navigator.geolocation.watchPosition(onPosition, (err) => {
      app.sharing.problem = err.code === err.PERMISSION_DENIED ? T().geoDenied : err.message;
      if (err.code === err.PERMISSION_DENIED) stopSharing();
      renderShare();
    }, { enableHighAccuracy: true, maximumAge: 0, timeout: 30000 });
    keepAwake();
    renderShare();
  }

  function stopSharing() {
    if (share.watchId !== null) navigator.geolocation.clearWatch(share.watchId);
    share.watchId = null;
    if (share.socket) { share.socket.onclose = null; share.socket.close(); }
    share.socket = null;
    share.buffer = [];
    if (share.wakeLock) { share.wakeLock.release().catch(() => {}); share.wakeLock = null; }
    app.sharing.on = false;
    app.sharing.state = 'IDLE';
    renderShare();
  }

  $('share-toggle').onchange = (e) => {
    if (!e.target.checked) { stopSharing(); return; }
    e.target.checked = false;
    if (store.get('bk_consent') === 'yes') { startSharing(); return; }
    $('consent').showModal();
  };
  $('c-yes').onclick = () => { store.set('bk_consent', 'yes'); $('consent').close(); startSharing(); };
  $('c-no').onclick = () => $('consent').close();
  document.addEventListener('visibilitychange', keepAwake);

  // ---------------------------------------------------------------- install (Add to Home screen)
  let installPrompt = null;
  window.addEventListener('beforeinstallprompt', (e) => {
    e.preventDefault();
    installPrompt = e;
    $('install').hidden = false;
  });
  $('install').onclick = async () => {
    if (!installPrompt) return;
    installPrompt.prompt();
    await installPrompt.userChoice;
    installPrompt = null;
    $('install').hidden = true;
  };
  if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => {});

  // ---------------------------------------------------------------- language
  function renderText() {
    const t = T();
    document.documentElement.lang = lang;
    $('title').textContent = t.title;
    document.title = t.title;
    $('lang').textContent = t.langButton;
    $('install').textContent = t.install;
    $('dir-title').textContent = t.direction;
    const consentText = { 'c-title': t.cTitle, 'c-1': t.c1, 'c-2': t.c2, 'c-3': t.c3, 'c-4': t.c4, 'c-yes': t.cYes, 'c-no': t.cNo };
    for (const [id, text] of Object.entries(consentText)) $(id).textContent = text;
    const ios = /iphone|ipad|ipod/i.test(navigator.userAgent);
    const standalone = window.matchMedia('(display-mode: standalone)').matches;
    $('install-hint').textContent = standalone ? '' : ios ? t.iosHint : t.androidHint;
    renderRoutes(); renderDirections(); renderStops(); renderArrivals(); renderShare(); drawBuses();
  }
  $('lang').onclick = () => { lang = lang === 'bn' ? 'en' : 'bn'; store.set('bk_lang', lang); renderText(); };

  function escapeHtml(s) {
    return String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }

  // ---------------------------------------------------------------- start
  async function start() {
    renderText();
    try {
      app.routes = await getJSON('/routes');
    } catch {
      banner(T().serverDown);
      setTimeout(start, 5000);
      return;
    }
    banner('');
    renderRoutes();
    // All routes' stops are needed to name directions in the arrivals list.
    Promise.all(app.routes.map(async (r) => {
      if (!app.details[r.id]) app.details[r.id] = await getJSON(`/routes/${encodeURIComponent(r.id)}`);
    })).then(renderArrivals).catch(() => {});
    const saved = store.get('bk_route');
    const first = app.routes.find((r) => r.id === saved) || app.routes[0];
    if (first) selectRoute(first.id);
  }
  start();
})();
