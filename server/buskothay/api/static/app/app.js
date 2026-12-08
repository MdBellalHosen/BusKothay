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
      shareRidingRoute: (r) => `Sharing your bus position · ${r}`,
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
      searchPh: 'Which bus? e.g. Ramjan, or a place', nearMe: '📍 Near me',
      recent: 'Your recent buses', allBuses: (n) => `All buses (${n})`, typeHint: (n) => `${n} buses. Type a bus company or a place to find yours.`,
      noMatch: 'No bus found with that name. Try another spelling or a stop name.',
      searching: 'Searching…', liveN: (n) => (n ? `${n} live` : ''),
      etaMe: 'Where is it? When will it reach me?', locating: 'Finding your location…',
      needLoc: 'Allow location to see when the bus reaches you, or pick your stop below.',
      walk: (m) => (m < 1000 ? `${m} m from you` : `${(m / 1000).toFixed(1)} km from you`),
      farRoute: (m) => `This bus does not pass near you (closest point ${(m / 1000).toFixed(1)} km away).`,
      towards: (s) => `Towards ${s}`, comingIn: (m) => (m < 1 ? 'Here now' : `${m} min`),
      awayKm: (d) => `${d.toFixed(1)} km away`, then: (list) => `then ${list}`,
      demoMode: 'Demo: the buses on this map are simulated, not real. Real buses appear when riders share.',
      notComing: 'No bus on the way yet.', passedYou: 'The buses on this side have already passed you.',
      crowdNote: 'Buses appear when riders on them share their location. Share yours when you ride.',
      nearTitle: 'Buses near you', nearNone: 'No bus routes within 600 m of you.',
      nextIn: (m) => `next in ${m} min`, noLive: 'no live bus yet',
      shareBus: 'Which bus are you on? (helps tell buses apart)', notSure: 'Not sure / skip',
      routeOf: (r) => `${r}`,
      alertBtn: '🔔 Tell me at 5 min', alertOn: '🔔 Alert on: you will hear when a bus is 5 min away (keep this page open)',
      alertCancel: 'Cancel', alertTitle: 'Your bus is coming',
      alertText: (bus, m) => (m < 1 ? `${bus} is reaching you now` : `${bus} is ${m} min away`),
      offline: 'No internet: showing saved routes. Live buses come back when you are online.',
    },
    bn: {
      title: 'বাস কোথায়', langButton: 'English', install: 'অ্যাপ ইনস্টল',
      shareTitle: 'আমার বাস যাত্রা শেয়ার করুন',
      shareOff: 'বন্ধ। আপনি তবুও বাস দেখতে পারবেন।',
      shareWaiting: 'চালু। বাসে ওঠার অপেক্ষায়। পেজটি খোলা রাখুন।',
      shareChecking: 'আপনি বাসে আছেন কিনা দেখা হচ্ছে…',
      shareRiding: 'আপনার বাসের অবস্থান শেয়ার হচ্ছে',
      shareRidingRoute: (r) => `আপনার বাসের অবস্থান শেয়ার হচ্ছে · ${r}`,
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
      searchPh: 'কোন বাস? যেমন রমজান, বা কোনো জায়গা', nearMe: '📍 আমার কাছে',
      recent: 'আপনার সাম্প্রতিক বাস', allBuses: (n) => `সব বাস (${n})`, typeHint: (n) => `${n}টি বাস। আপনার বাসের নাম বা কোনো জায়গার নাম লিখুন।`,
      noMatch: 'এই নামে কোনো বাস পাওয়া যায়নি। অন্য বানানে বা স্টপের নামে খুঁজুন।',
      searching: 'খোঁজা হচ্ছে…', liveN: (n) => (n ? `${n}টি লাইভ` : ''),
      etaMe: 'বাস কোথায়? আমার কাছে কখন আসবে?', locating: 'আপনার অবস্থান খোঁজা হচ্ছে…',
      needLoc: 'বাস কখন আপনার কাছে আসবে দেখতে লোকেশনের অনুমতি দিন, অথবা নিচে আপনার স্টপ বেছে নিন।',
      walk: (m) => (m < 1000 ? `আপনার থেকে ${m} মি` : `আপনার থেকে ${(m / 1000).toFixed(1)} কিমি`),
      farRoute: (m) => `এই বাস আপনার কাছ দিয়ে যায় না (সবচেয়ে কাছের জায়গা ${(m / 1000).toFixed(1)} কিমি দূরে)।`,
      towards: (s) => `${s} অভিমুখে`, comingIn: (m) => (m < 1 ? 'এখনই' : `${m} মিনিট`),
      awayKm: (d) => `${d.toFixed(1)} কিমি দূরে`, then: (list) => `তারপর ${list}`,
      demoMode: 'ডেমো: এই ম্যাপের বাসগুলো সিমুলেটেড, আসল নয়। যাত্রীরা শেয়ার করলে আসল বাস দেখা যাবে।',
      notComing: 'এখনো কোনো বাস আসছে না।', passedYou: 'এই দিকের বাসগুলো আপনাকে পার হয়ে গেছে।',
      crowdNote: 'বাসের যাত্রীরা লোকেশন শেয়ার করলে বাস দেখা যায়। বাসে উঠলে আপনিও শেয়ার করুন।',
      nearTitle: 'আপনার কাছের বাস', nearNone: 'আপনার ৬০০ মিটারের মধ্যে কোনো বাস রুট নেই।',
      nextIn: (m) => `পরের বাস ${m} মিনিটে`, noLive: 'এখনো লাইভ বাস নেই',
      shareBus: 'আপনি কোন বাসে আছেন? (বাস আলাদা করে চিনতে সাহায্য করে)', notSure: 'জানি না / বাদ দিন',
      routeOf: (r) => `${r}`,
      alertBtn: '🔔 ৫ মিনিট আগে জানাও', alertOn: '🔔 অ্যালার্ট চালু: বাস ৫ মিনিট দূরে এলে জানানো হবে (পেজটা খোলা রাখুন)',
      alertCancel: 'বাতিল', alertTitle: 'আপনার বাস আসছে',
      alertText: (bus, m) => (m < 1 ? `${bus} এখনই আপনার কাছে পৌঁছাচ্ছে` : `${bus} আর ${m} মিনিট দূরে`),
      offline: 'ইন্টারনেট নেই: সেভ করা রুট দেখানো হচ্ছে। অনলাইন হলে লাইভ বাস আবার দেখা যাবে।',
    },
  };
  let lang = store.get('bk_lang') || ((navigator.language || '').startsWith('bn') ? 'bn' : 'en');
  const T = () => TEXT[lang];
  const nameOf = (o) => (lang === 'bn' && o.name_bn ? o.name_bn : o.name);
  // What riders call a route: its bus company, else its name.
  const titleOf = (r) => (r.operators && r.operators.length ? nameOf(r.operators[0]) : nameOf(r));
  const subOf = (r) => (r.operators && r.operators.length ? nameOf(r) : r.id);
  const minutes = (s) => Math.floor(s / 60);

  // ---------------------------------------------------------------- state
  const app = {
    routes: [], byId: {}, details: {}, route: null, direction: 0, stop: null, buses: [], allBuses: [], arrivals: null,
    liveSocket: null, arrivalsTimer: null, results: null, query: '', near: null, me: null, etaMe: null, etaTimer: null, alert: null,
    sharing: { on: false, state: 'IDLE', routeId: null, sent: 0, problem: '', hint: '' },
  };

  function wsUrl(path) {
    return (location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + path;
  }

  async function getJSON(path) {
    const res = await fetch(path, { cache: 'no-store' });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  }

  function renderDemo() {
    const el = $('demo-banner');
    el.hidden = !app.demo;
    el.textContent = app.demo ? T().demoMode : '';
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
    for (const id of ['route', 'stops', 'selected', 'buses', 'me', 'board']) map.addSource(id, { type: 'geojson', data: empty });
    map.addLayer({ id: 'route-casing', type: 'line', source: 'route', paint: { 'line-color': '#fff', 'line-width': 9 }, layout: { 'line-cap': 'round', 'line-join': 'round' } });
    map.addLayer({ id: 'route-line', type: 'line', source: 'route', paint: { 'line-color': ['get', 'color'], 'line-width': 5 }, layout: { 'line-cap': 'round', 'line-join': 'round' } });
    map.addLayer({ id: 'stops-layer', type: 'circle', source: 'stops', paint: { 'circle-radius': 5, 'circle-color': '#fff', 'circle-stroke-color': '#444', 'circle-stroke-width': 1.5 } });
    map.addLayer({ id: 'selected-layer', type: 'circle', source: 'selected', paint: { 'circle-radius': 9, 'circle-color': '#f9a825', 'circle-stroke-color': '#fff', 'circle-stroke-width': 2 } });
    map.addLayer({ id: 'board-layer', type: 'circle', source: 'board', paint: { 'circle-radius': 7, 'circle-color': '#fff', 'circle-stroke-color': '#0e7c4a', 'circle-stroke-width': 3 } });
    map.addLayer({ id: 'me-layer', type: 'circle', source: 'me', paint: { 'circle-radius': 8, 'circle-color': '#1a73e8', 'circle-stroke-color': '#fff', 'circle-stroke-width': 3 } });
    map.addLayer({ id: 'buses-layer', type: 'circle', source: 'buses', paint: { 'circle-radius': ['get', 'radius'], 'circle-color': ['get', 'color'], 'circle-opacity': ['get', 'opacity'], 'circle-stroke-color': '#fff', 'circle-stroke-width': 3 } });
    map.on('click', 'buses-layer', (e) => {
      const id = e.features && e.features[0] && e.features[0].properties.route_id;
      if (id && !app.route && app.byId[id]) selectRoute(id);
    });
    map.on('mouseenter', 'buses-layer', () => { map.getCanvas().style.cursor = 'pointer'; });
    map.on('mouseleave', 'buses-layer', () => { map.getCanvas().style.cursor = ''; });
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
    drawMe();
  });

  function setData(id, data) {
    if (mapReady && map.getSource(id)) map.getSource(id).setData(data);
  }

  function drawRoute() {
    const d = app.route;
    if (!d) { setData('route', empty); setData('stops', empty); return; }
    setData('route', { type: 'Feature', properties: { color: d.color }, geometry: d.geometry });
    setData('stops', { type: 'FeatureCollection', features: (d.stops['0'] || []).map((s) => (
      { type: 'Feature', properties: { id: s.id }, geometry: { type: 'Point', coordinates: [s.lon, s.lat] } })) });
  }

  function drawBuses() {
    // A bus company picked: its buses, big. Nothing picked: every bus in the city, small, in its route's colour.
    const list = app.route ? app.buses : app.allBuses;
    setData('buses', { type: 'FeatureCollection', features: list.map((b) => {
      const color = app.route ? app.route.color : (app.byId[b.route_id] || {}).color || '#1E88E5';
      return {
        type: 'Feature',
        properties: {
          color: b.confirmed ? color : '#9E9E9E',
          opacity: b.age_s > 30 ? 0.45 : 1,
          radius: app.route ? 10 : 6,
          route_id: b.route_id || '',
        },
        geometry: { type: 'Point', coordinates: [b.lon, b.lat] },
      };
    }) });
    $('live').style.display = list.length || app.route ? 'block' : 'none';
    $('live').textContent = T().live(list.length);
  }

  let allBusesTimer = null;
  async function loadAllBuses() {
    clearTimeout(allBusesTimer);
    if (!app.route) {
      try {
        app.allBuses = (await getJSON('/buses')).buses;
        drawBuses();
      } catch { /* server asleep or offline: try again later */ }
    }
    allBusesTimer = setTimeout(loadAllBuses, 8000);
  }

  function drawMe() {
    const me = app.me;
    setData('me', me ? { type: 'Feature', properties: {}, geometry: { type: 'Point', coordinates: [me.lon, me.lat] } } : empty);
    const e = app.etaMe;
    setData('board', e && e.directions ? { type: 'FeatureCollection', features: e.directions.slice(0, 1).map((d) => (
      { type: 'Feature', properties: {}, geometry: { type: 'Point', coordinates: [d.board_lon, d.board_lat] } })) } : empty);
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

  // ---------------------------------------------------------------- finding a bus
  function recentIds() {
    try { return JSON.parse(store.get('bk_recent') || '[]').filter((id) => app.byId[id]); } catch { return []; }
  }

  function remember(id) {
    store.set('bk_recent', JSON.stringify([id, ...recentIds().filter((x) => x !== id)].slice(0, 5)));
  }

  function routeItem(r, right, sub) {
    const b = document.createElement('button');
    b.className = 'item';
    const live = r.live_buses ? `<span class="pill">${escapeHtml(T().liveN(r.live_buses))}</span>` : '';
    b.innerHTML = `<span class="dot" style="background:${escapeHtml(r.color)}"></span>` +
      `<div class="grow"><div class="t">${escapeHtml(titleOf(r))}${live}</div>` +
      `<div class="muted">${escapeHtml(sub || subOf(r))}</div></div>` +
      (right ? `<div class="eta">${escapeHtml(right)}</div>` : '');
    return b;
  }

  function renderResults() {
    const t = T();
    const box = $('results');
    box.innerHTML = '';
    const head = (text) => { const h = document.createElement('h2'); h.textContent = text; box.appendChild(h); };
    const note = (text) => { const d = document.createElement('div'); d.className = 'muted'; d.textContent = text; box.appendChild(d); };
    if (app.route) return; // the route card is showing
    if (app.near) {
      head(t.nearTitle);
      if (app.near === 'loading') { note(t.locating); return; }
      if (app.near.error) { note(app.near.error); return; }
      if (!app.near.length) { note(t.nearNone); return; }
      for (const r of app.near) {
        const right = r.next_eta_s !== null ? t.comingIn(minutes(r.next_eta_s)) : '';
        const b = routeItem(r, right, `${t.walk(r.walk_m)} · ${r.next_eta_s !== null ? subOf(r) : t.noLive}`);
        b.onclick = () => selectRoute(r.id, { etaMe: true });
        box.appendChild(b);
      }
      return;
    }
    if (app.query) {
      if (app.results === null) { note(t.searching); return; }
      if (!app.results.length) { note(t.noMatch); return; }
      for (const r of app.results) {
        const b = routeItem(r);
        b.onclick = () => selectRoute(r.id);
        box.appendChild(b);
      }
      return;
    }
    const recent = recentIds();
    if (recent.length) {
      head(t.recent);
      for (const id of recent) {
        const b = routeItem(app.byId[id]);
        b.onclick = () => selectRoute(id);
        box.appendChild(b);
      }
    }
    if (app.routes.length <= 30) {
      head(t.allBuses(app.routes.length));
      for (const r of [...app.routes].sort((x, y) => titleOf(x).localeCompare(titleOf(y)))) {
        const b = routeItem(r);
        b.onclick = () => selectRoute(r.id);
        box.appendChild(b);
      }
    } else {
      note(t.typeHint(app.routes.length));
    }
  }

  let searchTimer = null;
  let searchSeq = 0;
  function onSearchInput() {
    app.query = $('q').value.trim();
    app.near = null;
    app.results = null;
    if (app.route) closeRoute(false);
    renderResults();
    clearTimeout(searchTimer);
    if (!app.query) return;
    const seq = ++searchSeq;
    searchTimer = setTimeout(async () => {
      try {
        const data = await getJSON(`/search?q=${encodeURIComponent(app.query)}`);
        if (seq !== searchSeq) return;
        app.results = data.routes;
      } catch {
        // Offline or server busy: a plain local match is better than nothing.
        const q = app.query.toLowerCase();
        app.results = app.routes.filter((r) => [titleOf(r), r.name, r.name_bn, r.id].join(' ').toLowerCase().includes(q));
      }
      renderResults();
    }, 200);
  }

  function getPosition() {
    return new Promise((resolve, reject) => {
      if (!('geolocation' in navigator)) { reject(new Error(T().noGeo)); return; }
      navigator.geolocation.getCurrentPosition(
        (pos) => resolve({ lat: pos.coords.latitude, lon: pos.coords.longitude, accuracy: pos.coords.accuracy }),
        (err) => reject(new Error(err.code === err.PERMISSION_DENIED ? T().needLoc : err.message)),
        { enableHighAccuracy: true, maximumAge: 30000, timeout: 20000 },
      );
    });
  }

  async function nearMe() {
    $('q').value = '';
    app.query = '';
    if (app.route) closeRoute(false);
    app.near = 'loading';
    renderResults();
    try {
      app.me = await getPosition();
      drawMe();
      map.easeTo({ center: [app.me.lon, app.me.lat], zoom: 14 });
      const data = await getJSON(`/near?lat=${app.me.lat}&lon=${app.me.lon}&radius_m=600`);
      app.near = data.routes;
    } catch (e) {
      app.near = { error: e.message || T().serverDown };
    }
    renderResults();
  }

  function closeRoute(render = true) {
    app.route = null;
    app.buses = [];
    app.etaMe = null;
    clearInterval(app.etaTimer);
    clearInterval(app.arrivalsTimer);
    if (app.liveSocket) { app.liveSocket.onclose = null; app.liveSocket.close(); app.liveSocket = null; }
    $('route-card').hidden = true;
    drawRoute(); drawBuses(); drawMe();
    loadAllBuses();
    if (render) renderResults();
  }

  // ---------------------------------------------------------------- where is my bus, and when will it reach me
  function renderEtaMe() {
    const t = T();
    const box = $('eta-box');
    const e = app.etaMe;
    box.innerHTML = '';
    if (!e) return;
    const add = (cls, html) => { const d = document.createElement('div'); d.className = cls; d.innerHTML = html; box.appendChild(d); };
    if (e === 'loading') { add('muted', escapeHtml(t.locating)); return; }
    if (e.error) { add('err', escapeHtml(e.error)); return; }
    add('muted', escapeHtml(e.walk_m > 1500 ? t.farRoute(e.walk_m) : t.walk(e.walk_m)));
    for (const d of e.directions) {
      const to = lang === 'bn' && d.towards_bn ? d.towards_bn : d.towards || '';
      let html = `<div>${escapeHtml(t.towards(to))}</div>`;
      if (d.buses.length) {
        const first = d.buses[0];
        const more = d.buses.slice(1, 3).map((b) => t.comingIn(minutes(b.eta_s)));
        html += `<div><span class="big">${escapeHtml(t.comingIn(minutes(first.eta_s)))}</span> ` +
          `<span class="muted">· ${escapeHtml(t.awayKm(first.distance_m / 1000))}` +
          `${first.confirmed ? '' : ' · ' + escapeHtml(t.uncertain)}` +
          `${more.length ? ' · ' + escapeHtml(t.then(more.join(', '))) : ''}</span></div>`;
      } else {
        html += `<div class="muted">${escapeHtml(d.live ? t.passedYou : t.notComing)}</div>`;
      }
      const row = document.createElement('div');
      row.className = 'etadir';
      row.innerHTML = html;
      const on = app.alert && app.alert.routeId === app.route.id && app.alert.direction === d.direction;
      if (on) {
        const note = document.createElement('div');
        note.className = 'muted';
        note.textContent = t.alertOn + ' ';
        const cancel = document.createElement('button');
        cancel.className = 'btn small';
        cancel.textContent = t.alertCancel;
        cancel.onclick = () => { app.alert = null; renderEtaMe(); };
        note.appendChild(cancel);
        row.appendChild(note);
      } else {
        const btn = document.createElement('button');
        btn.className = 'btn small';
        btn.textContent = t.alertBtn;
        btn.onclick = () => setAlert(d.direction);
        row.appendChild(btn);
      }
      box.appendChild(row);
    }
    if (!e.live_buses) add('muted', escapeHtml(t.crowdNote));
  }

  // "Tell me when the bus is 5 minutes away": checked on every refresh while the page is open.
  const ALERT_S = 5 * 60;

  function setAlert(direction) {
    app.alert = { routeId: app.route.id, direction };
    if ('Notification' in window && Notification.permission === 'default') {
      Notification.requestPermission().catch(() => {});
    }
    renderEtaMe();
    checkAlert();
  }

  function alertDue(etaMe, alert) {
    if (!alert || !etaMe || !etaMe.directions) return null;
    const d = etaMe.directions.find((x) => x.direction === alert.direction);
    const first = d && d.buses && d.buses[0];
    return first && first.eta_s <= ALERT_S ? first : null;
  }

  function checkAlert() {
    const a = app.alert;
    if (!a || !app.route || app.route.id !== a.routeId) return;
    const bus = alertDue(app.etaMe, a);
    if (!bus) return;
    app.alert = null;
    const t = T();
    const text = t.alertText(titleOf(app.route), minutes(bus.eta_s));
    ring(t.alertTitle, text);
    renderEtaMe();
  }

  function ring(title, text) {
    banner(`🔔 ${text}`);
    setTimeout(() => banner(''), 60000);
    try { navigator.vibrate && navigator.vibrate([400, 200, 400, 200, 400]); } catch {}
    try {
      const ctx = new (window.AudioContext || window.webkitAudioContext)();
      [0, 0.5, 1].forEach((at) => {
        const o = ctx.createOscillator(); const g = ctx.createGain();
        o.frequency.value = 880; o.connect(g); g.connect(ctx.destination);
        g.gain.setValueAtTime(0.2, ctx.currentTime + at);
        o.start(ctx.currentTime + at); o.stop(ctx.currentTime + at + 0.3);
      });
    } catch {}
    if (!('Notification' in window) || Notification.permission !== 'granted') return;
    const opts = { body: text, icon: '/app/icons/icon-192.png', tag: 'bus-alert', renotify: true };
    // Android Chrome only shows notifications through the service worker.
    if (navigator.serviceWorker && navigator.serviceWorker.controller) {
      navigator.serviceWorker.ready.then((reg) => reg.showNotification(title, opts)).catch(() => {});
    } else {
      try { new Notification(title, opts); } catch {}
    }
  }

  async function loadEtaMe(fresh) {
    const id = app.route && app.route.id;
    if (!id) return;
    try {
      if (fresh || !app.me) { app.me = await getPosition(); drawMe(); }
      const data = await getJSON(`/routes/${encodeURIComponent(id)}/eta-to?lat=${app.me.lat}&lon=${app.me.lon}`);
      if (!app.route || app.route.id !== id) return;
      app.etaMe = data;
      checkAlert();
    } catch (e) {
      if (!app.route || app.route.id !== id) return;
      app.etaMe = { error: e.message || T().serverDown };
    }
    renderEtaMe();
    drawMe();
  }

  function startEtaMe(fresh) {
    app.etaMe = 'loading';
    renderEtaMe();
    clearInterval(app.etaTimer);
    loadEtaMe(fresh).then(() => {
      if (app.me && app.route) app.etaTimer = setInterval(() => loadEtaMe(false), 10000);
    });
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
      const r = app.byId[a.route_id] || { id: a.route_id, name: a.route_id, color: '#1E88E5', directions: [] };
      const dir = (r.directions || []).find((x) => x.direction === a.direction);
      const to = dir ? (lang === 'bn' && dir.to_bn ? dir.to_bn : dir.to) : '';
      const row = document.createElement('div');
      row.className = 'arrival';
      row.innerHTML =
        `<span class="dot" style="background:${a.confirmed ? escapeHtml(r.color) : '#9E9E9E'}"></span>` +
        `<div class="what"><div><b>${escapeHtml(titleOf(r))}</b> · ${escapeHtml(to ? t.to(to) : '')}</div>` +
        `<div class="muted">${t.km(a.distance_m / 1000)}${a.confirmed ? '' : ' · ' + t.uncertain}</div></div>` +
        `<div class="eta">${a.eta_s < 60 ? t.now : t.min(Math.floor(a.eta_s / 60))}</div>`;
      box.appendChild(row);
    }
  }

  async function selectRoute(id, opts = {}) {
    store.set('bk_route', id);
    remember(id);
    app.buses = [];
    app.arrivals = null;
    app.etaMe = null;
    clearInterval(app.etaTimer);
    clearInterval(app.arrivalsTimer);
    try {
      app.route = app.details[id] || (app.details[id] = await getJSON(`/routes/${encodeURIComponent(id)}`));
    } catch (e) {
      banner(T().serverDown);
      return;
    }
    banner('');
    app.direction = 0;
    const saved = store.get('bk_stop');
    app.stop = currentStops().find((s) => s.id === saved) || null;
    $('route-card').hidden = false;
    renderRouteCard(); renderResults(); renderDirections(); renderStops(); renderArrivals(); renderEtaMe();
    drawRoute(); drawBuses(); drawSelected(); drawMe();
    fit(app.route.geometry);
    connectLive(id);
    getJSON(`/routes/${encodeURIComponent(id)}/buses`).then((snap) => {
      if (app.route && app.route.id === id && !app.buses.length) { app.buses = snap.buses; drawBuses(); }
    }).catch(() => {});
    if (app.stop) selectStop(app.stop);
    if (opts.etaMe) startEtaMe(false);
    $('route-card').scrollIntoView({ block: 'nearest' });
  }

  function renderRouteCard() {
    const r = app.route;
    if (!r) return;
    $('rc-dot').style.background = r.color;
    $('rc-title').textContent = titleOf(r);
    const others = (r.operators || []).slice(1).map(nameOf);
    $('rc-sub').textContent = [subOf(r), ...others, r.info].filter(Boolean).join(' · ');
    $('eta-me').textContent = T().etaMe;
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
      else if (s.state === 'RIDING') status = s.routeId && app.byId[s.routeId] ? t.shareRidingRoute(titleOf(app.byId[s.routeId])) : t.shareRiding;
      else status = t.shareWaiting;
      if (s.sent) status += ` · ${t.sent(s.sent)}`;
    }
    $('share-status').textContent = status;
    $('share-problem').textContent = s.problem;
    $('share-bus-label').textContent = t.shareBus;
    const sel = $('share-bus');
    const opts = [['', t.notSure], ...[...app.routes].sort((a, b) => titleOf(a).localeCompare(titleOf(b)))
      .map((r) => [r.id, `${titleOf(r)} · ${subOf(r)}`])];
    if (sel.options.length !== opts.length || sel.dataset.lang !== lang) {
      sel.innerHTML = '';
      for (const [v, label] of opts) sel.add(new Option(label, v));
      sel.dataset.lang = lang;
    }
    sel.value = s.hint || '';
  }

  function setHint(id) {
    app.sharing.hint = id;
    store.set('bk_share_bus', id ? `${new Date().toISOString().slice(0, 10)}|${id}` : '');
    renderShare();
  }

  function savedHint() {
    const [day, id] = (store.get('bk_share_bus') || '').split('|');
    return day === new Date().toISOString().slice(0, 10) && id ? id : '';
  }

  async function buildDetector() {
    const net = await getJSON('/network');
    share.lineById = Object.fromEntries(net.routes.map((r) => [r.id, r.line]));
    const lines = net.routes.map((r) => r.line);
    const stops = net.routes.flatMap((r) => r.stops);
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
    const hint = app.sharing.hint && app.byId[app.sharing.hint] ? app.sharing.hint : '';
    if (hint) ping.route_id = hint;
    // The rider said which bus they are on: share at once while they are on
    // that bus's road, without waiting minutes for ride detection.
    const hintLine = hint && share.lineById ? share.lineById[hint] : null;
    const onHinted = !!hintLine && c.accuracy <= 50 && RIDE.lineDistance(hintLine, c.latitude, c.longitude) <= 60;
    if (hint) {
      if (onHinted) share.offHintSince = null;
      else if (share.offHintSince == null) share.offHintSince = ts;
      else if (ts - share.offHintSince > 180) { share.offHintSince = null; setHint(''); } // got off that bus
    }
    if (onHinted) {
      if (share.buffer.length) { share.buffer.forEach(sendPing); share.buffer = []; }
      sendPing(ping);
      if (app.sharing.state !== 'RIDING' || app.sharing.routeId !== hint) {
        app.sharing.state = 'RIDING';
        app.sharing.routeId = hint;
        renderShare();
      }
      return;
    }
    if (after === 'CANDIDATE') {
      share.buffer.push(ping);
      if (share.buffer.length > 36) share.buffer.shift();
    } else if (after === 'RIDING') {
      if (before !== 'RIDING') { share.buffer.forEach(sendPing); share.buffer = []; }
      sendPing(ping);
    } else {
      share.buffer = [];
    }
    if (after !== app.sharing.state) {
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
    app.sharing = { on: true, state: 'IDLE', routeId: null, sent: 0, problem: '', hint: app.sharing.hint };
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
  $('share-bus').onchange = (e) => setHint(e.target.value);
  $('q').addEventListener('input', onSearchInput);
  $('near-btn').onclick = nearMe;
  $('eta-me').onclick = () => startEtaMe(true);
  $('rc-close').onclick = () => closeRoute(true);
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
    if (app.route !== undefined) renderDemo();
    document.documentElement.lang = lang;
    $('title').textContent = t.title;
    document.title = t.title;
    $('lang').textContent = t.langButton;
    $('install').textContent = t.install;
    $('dir-title').textContent = t.direction;
    $('q').placeholder = t.searchPh;
    $('near-btn').textContent = t.nearMe;
    const consentText = { 'c-title': t.cTitle, 'c-1': t.c1, 'c-2': t.c2, 'c-3': t.c3, 'c-4': t.c4, 'c-yes': t.cYes, 'c-no': t.cNo };
    for (const [id, text] of Object.entries(consentText)) $(id).textContent = text;
    const ios = /iphone|ipad|ipod/i.test(navigator.userAgent);
    const standalone = window.matchMedia('(display-mode: standalone)').matches;
    $('install-hint').textContent = standalone ? '' : ios ? t.iosHint : t.androidHint;
    renderResults(); renderRouteCard(); renderDirections(); renderStops(); renderArrivals(); renderEtaMe(); renderShare(); drawBuses();
  }
  $('lang').onclick = () => { lang = lang === 'bn' ? 'en' : 'bn'; store.set('bk_lang', lang); renderText(); };

  function escapeHtml(s) {
    return String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }

  // ---------------------------------------------------------------- start
  function renderOnline() {
    const el = $('offline-banner');
    if (el) { el.hidden = navigator.onLine; el.textContent = T().offline; }
  }
  window.addEventListener('online', renderOnline);
  window.addEventListener('offline', renderOnline);

  async function start() {
    renderText();
    renderOnline();
    getJSON('/health').then((h) => { app.demo = !!h.demo; renderDemo(); }).catch(() => {});
    try {
      app.routes = await getJSON('/routes');
    } catch {
      banner(T().serverDown);
      setTimeout(start, 5000);
      return;
    }
    banner('');
    app.byId = Object.fromEntries(app.routes.map((r) => [r.id, r]));
    app.sharing.hint = savedHint();
    loadAllBuses();
    renderResults();
    renderShare();
    // Open a bus straight from a link: /?bus=ramjan
    const fromLink = new URLSearchParams(location.search).get('bus');
    if (fromLink && app.byId[fromLink]) selectRoute(fromLink);
    else if (app.routes.length === 1) selectRoute(app.routes[0].id);
  }
  start();
})();
