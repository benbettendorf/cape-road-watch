// Cape Road Watch service worker: the app works offline with the last events it loaded.
// App files: cache first (refreshed on each new version). Event data and the page: network first, saved copy when offline.
const VERSION = "__VERSION__";
const SHELL = "shell-" + VERSION;
const DATA = "data-v1";
const SHELL_FILES = __SHELL_FILES__;

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(SHELL).then((c) => c.addAll(SHELL_FILES)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys()
    .then((keys) => Promise.all(keys.filter((k) => k.startsWith("shell-") && k !== SHELL).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

function withTimeout(p, ms) {
  return new Promise((resolve, reject) => { const t = setTimeout(() => reject(new Error("timeout")), ms); p.then((r) => { clearTimeout(t); resolve(r); }, (e) => { clearTimeout(t); reject(e); }); });
}

async function networkFirst(request, cacheName, key, markOffline) {
  const cache = await caches.open(cacheName);
  try {
    const res = await withTimeout(fetch(request), 8000);
    if (res.ok) cache.put(key, res.clone());
    return res;
  } catch (err) {
    const hit = await cache.match(key);
    if (!hit) return Response.error();
    if (!markOffline) return hit;
    const headers = new Headers(hit.headers);
    headers.set("x-rw-offline", "1");
    return new Response(await hit.blob(), { status: 200, headers });
  }
}

self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  if (url.pathname.endsWith(".json")) { e.respondWith(networkFirst(req, DATA, url.pathname, true)); return; }
  if (url.pathname.startsWith("/cal/") || url.pathname.startsWith("/e/")) return; // calendar files and event pages go straight to the network
  if (req.mode === "navigate") {
    const key = url.pathname === "/index.html" ? "/" : url.pathname.replace(/\.html$/, "");
    e.respondWith(networkFirst(req, SHELL, key, false));
    return;
  }
  e.respondWith(caches.match(req, { ignoreSearch: true }).then((hit) => hit || fetch(req)));
});

// Disruption alerts: show the notification the alert service sent, and open the event when it's tapped.
self.addEventListener("push", (e) => {
  let d = {};
  try { d = e.data ? e.data.json() : {}; } catch (err) { d = { body: e.data ? e.data.text() : "" }; }
  const title = d.title || "Cape Road Watch";
  e.waitUntil(self.registration.showNotification(title, {
    body: d.body || "Something big is coming up. Open the app for details.",
    icon: "/icons/icon-192.png",
    badge: "/icons/monochrome-512.png",
    tag: d.tag || "rw-alert",
    data: { url: d.url || "/" },
  }));
});
self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  const url = new URL((e.notification.data && e.notification.data.url) || "/", self.location.origin).href;
  e.waitUntil(self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((list) => {
    for (const c of list) { if (c.url === url && "focus" in c) return c.focus(); }
    return self.clients.openWindow(url);
  }));
});
