// Service worker : toujours la version en ligne d'abord (pages revalidées), le cache ne sert qu'hors ligne.
const CACHE = "bouquilibre-v2";
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil(
  caches.keys().then((cles) => Promise.all(cles.filter((c) => c !== CACHE).map((c) => caches.delete(c)))).then(() => self.clients.claim())
));
self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin) return;
  const page = e.request.mode === "navigate" || url.pathname.endsWith(".html") || url.pathname.endsWith(".json");
  e.respondWith(
    fetch(page ? new Request(e.request, { cache: "no-cache" }) : e.request).then((rep) => {
      const copie = rep.clone();
      caches.open(CACHE).then((c) => c.put(e.request, copie));
      return rep;
    }).catch(() => caches.match(e.request))
  );
});
