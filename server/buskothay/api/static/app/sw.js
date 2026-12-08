/* Service worker: lets BusKothay open from the home screen and keeps the app
 * shell and route data available on a bad connection. Live data (buses,
 * arrivals, WebSockets) is never cached.
 */
const CACHE = 'buskothay-v4';
const SHELL = [
  '/',
  '/app/app.js',
  '/app/ride.js',
  '/app/manifest.webmanifest',
  '/app/icons/icon-192.png',
  '/app/icons/icon-512.png',
];
const CDN = 'https://unpkg.com/maplibre-gl@4.7.1/';

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  const isShell = url.origin === self.location.origin && (SHELL.includes(url.pathname) || url.pathname.startsWith('/app/'));
  const isMapLib = req.url.startsWith(CDN);
  // Route and stop data (not live buses) is kept too, so routes still open offline.
  const isRouteData = url.origin === self.location.origin &&
    (['/routes', '/network', '/ride-model'].includes(url.pathname) || /^\/routes\/[^/]+$/.test(url.pathname));
  if (!isShell && !isMapLib && !isRouteData) return; // live API, tiles, WebSockets: straight to the network

  // Network first, so updates arrive at once; the cache is the fallback when offline.
  event.respondWith(
    fetch(req)
      .then((res) => {
        if (res.ok) {
          const copy = res.clone();
          caches.open(CACHE).then((c) => c.put(req, copy));
        }
        return res;
      })
      .catch(() => caches.match(req).then((hit) => hit || Promise.reject(new Error('offline')))),
  );
});
