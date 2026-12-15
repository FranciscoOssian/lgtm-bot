/* Minimal service worker: makes the app installable and shows an offline page.
   Never caches /api (live data, SSE, secrets stay out of caches). */
const CACHE = "shell-v1";
self.addEventListener("install", (e) => { e.waitUntil(caches.open(CACHE).then((c) => c.add("/offline.html")).then(() => self.skipWaiting())); });
self.addEventListener("activate", (e) => { e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== CACHE).map((k) => caches.delete(k)))).then(() => self.clients.claim())); });
self.addEventListener("fetch", (e) => {
  const r = e.request, u = new URL(r.url);
  if (r.method !== "GET" || u.origin !== location.origin || u.pathname.startsWith("/api")) return;
  if (r.mode === "navigate") e.respondWith(fetch(r).catch(() => caches.match("/offline.html")));
});
