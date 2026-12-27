// KhetSathi 360 — Offline Field Service Worker (PWA)
// Enables zero-connectivity field operations for Indian farmers

const CACHE_NAME = 'khetsathi-v6.9-area-policy';
const STATIC_ASSETS = [
  '/',
  '/ui',
  '/fpo',
  '/future',
  '/static/styles.css?v=5.8',
  '/static/field-refresh.css?v=3',
  '/static/farmer-modules.js?v=6.8',
  '/static/fpo-console.js?v=6.4',
  '/static/vaani-copilot.js?v=6.5',
  '/static/favicon.svg?v=2',
  '/static/icon-192.png?v=2',
  '/static/icon-512.png?v=2',
  '/static/field-landscape.svg?v=1',
  '/static/field-icons.svg?v=1',
  '/static/icons-sprite.svg',
  '/static/locales/en.json',
  '/static/locales/hi.json',
  '/static/i18n.js?v=6.4',
  '/static/land-area-policy.js?v=1',
  '/static/email-recovery.js?v=1',
  '/static/locales/mr.json',
  '/static/locales/pa.json',
  '/static/locales/bn.json',
  '/static/locales/gu.json',
  '/static/locales/kn.json',
  '/static/locales/ta.json',
  '/static/locales/te.json',
  '/static/locales/ml.json',
  '/static/manifest.json',
  'https://cdn.tailwindcss.com/3.4.17',
  'https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js',
  'https://unpkg.com/leaflet@1.9.4/dist/leaflet.css',
  'https://unpkg.com/leaflet@1.9.4/dist/leaflet.js',
  'https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=Noto+Sans+Devanagari:wght@400;600;700;800&display=swap'
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => {
      console.log('[KhetSathi SW] Pre-caching static assets');
      return Promise.allSettled(STATIC_ASSETS.map((asset) => cache.add(asset)));
    }).then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) => {
      return Promise.all(
        keys.map((key) => {
          if (key !== CACHE_NAME) {
            console.log('[KhetSathi SW] Evicting stale cache:', key);
            return caches.delete(key);
          }
        })
      );
    }).then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  const req = event.request;
  const url = new URL(req.url);

  // Probe responses must always represent current reachability, never a cached success.
  if (url.pathname === '/api/v1/liveness' || url.pathname === '/api/v1/health') {
    event.respondWith(fetch(req, { cache: 'no-store' }));
    return;
  }

  // Only cache safe, non-authenticated GET API requests; never cache POST or personal farmer/voice data
  if (url.pathname.startsWith('/api/v1/')) {
    if (
      req.method !== 'GET' ||
      req.headers.has('authorization') ||
      url.pathname.startsWith('/api/v1/farmers/') ||
      url.pathname.startsWith('/api/v1/auth/') ||
      url.pathname.startsWith('/api/v1/voice/') ||
      url.pathname.startsWith('/api/v1/fpo/clusters/') ||
      url.pathname.startsWith('/api/v1/fpo/enrollments/') ||
      url.pathname.startsWith('/api/v1/fpo/records') ||
      url.pathname.startsWith('/api/v1/fpo/events')
    ) {
      event.respondWith(fetch(req));
      return;
    }
    event.respondWith(
      fetch(req)
        .then((response) => {
          if (response && response.status === 200) {
            const respClone = response.clone();
            caches.open(CACHE_NAME).then((cache) => {
              cache.put(req, respClone);
            });
          }
          return response;
        })
        .catch(async () => {
          const cached = await caches.match(req);
          if (cached) {
            console.log('[KhetSathi SW] Serving cached API response for:', url.pathname);
            return cached;
          }
          // Return offline fallback JSON
          return new Response(
            JSON.stringify({
              offline: true,
              message: 'इंटरनेट कनेक्शन उपलब्ध नहीं है। ऑफलाइन मोड सक्रिय है।',
              note: 'Using stored agronomic models and district baselines.'
            }),
            {
              status: 200,
              headers: { 'Content-Type': 'application/json' }
            }
          );
        })
    );
    return;
  }

  // For HTML navigation, app JS, and locale packs: Network-first so fresh UI & translations load immediately when online
  if (
    req.mode === 'navigate' ||
    url.pathname.startsWith('/static/locales/') ||
    url.pathname.endsWith('/vaani-copilot.js') ||
    (req.headers.get('accept') && req.headers.get('accept').includes('text/html'))
  ) {
    event.respondWith(
      fetch(req)
        .then((networkResp) => {
          if (networkResp && networkResp.status === 200) {
            const respClone = networkResp.clone();
            caches.open(CACHE_NAME).then((cache) => cache.put(req, respClone));
          }
          return networkResp;
        })
        .catch(async () => {
          const cached = await caches.match(req);
          return cached || (await caches.match('/')) || new Response('ऑफलाइन मोड: पेज लोड नहीं हो सका।', {
            status: 503,
            headers: { 'Content-Type': 'text/plain; charset=utf-8' }
          });
        })
    );
    return;
  }

  // For static assets (scripts, styles, fonts, images): Cache-first / Stale-while-revalidate
  event.respondWith(
    caches.match(req).then((cached) => {
      const fetchPromise = fetch(req)
        .then((networkResp) => {
          if (networkResp && networkResp.status === 200) {
            const respClone = networkResp.clone();
            caches.open(CACHE_NAME).then((cache) => cache.put(req, respClone));
          }
          return networkResp;
        })
        .catch(() => cached);

      return cached || fetchPromise;
    })
  );
});
