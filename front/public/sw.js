/* Service worker: installability, offline page, and Web Push notifications.
   Never caches /api (live data, SSE, secrets stay out of caches). */
const CACHE = "shell-v1";
self.addEventListener("install", (e) => { e.waitUntil(caches.open(CACHE).then((c) => c.add("/offline.html")).then(() => self.skipWaiting())); });
self.addEventListener("activate", (e) => { e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== CACHE).map((k) => caches.delete(k)))).then(() => self.clients.claim())); });
self.addEventListener("fetch", (e) => {
  const r = e.request, u = new URL(r.url);
  if (r.method !== "GET" || u.origin !== location.origin || u.pathname.startsWith("/api")) return;
  if (r.mode === "navigate") e.respondWith(fetch(r).catch(() => caches.match("/offline.html")));
});

/* Push payload: {title, body, link, tag}. Self-contained: the SW has no access to the API key. */
self.addEventListener("push", (e) => {
  let d = {};
  try { d = e.data ? e.data.json() : {}; } catch { d = { body: e.data ? e.data.text() : "" }; }
  const title = d.title || "Agent";
  const opts = { body: d.body || "", tag: d.tag || "agent", data: { link: d.link || "/" }, icon: "/icons/icon-192.png", badge: "/icons/icon-192.png" };
  e.waitUntil(self.registration.showNotification(title, opts));
});

/* The browser rotated the subscription: tell any open page so it can re-register with the server. */
self.addEventListener("pushsubscriptionchange", (e) => {
  e.waitUntil((async () => {
    const wins = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    for (const c of wins) c.postMessage({ type: "pushsubscriptionchange" });
  })());
});

self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  const link = (e.notification.data && e.notification.data.link) || "/";
  const url = new URL(link, self.location.origin).href;
  e.waitUntil((async () => {
    const wins = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    for (const c of wins) {
      if (new URL(c.url).origin === self.location.origin) {
        await c.focus().catch(() => {});
        if ("navigate" in c) { try { await c.navigate(url); } catch { /* cross-origin or detached */ } }
        return;
      }
    }
    await self.clients.openWindow(url);
  })());
});
