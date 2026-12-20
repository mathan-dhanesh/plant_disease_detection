// service-worker.js
// Basic offline caching so the app shell loads even with poor connectivity.
// The /predict API call still needs internet (model runs on the server).

const CACHE_NAME = "leafscout-v1";
const urlsToCache = [
  "/",
  "/manifest.json"
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(urlsToCache))
  );
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((names) =>
      Promise.all(
        names.filter((name) => name !== CACHE_NAME).map((name) => caches.delete(name))
      )
    )
  );
  self.clients.claim();
});

self.addEventListener("fetch", (event) => {
  if (event.request.method !== "GET") {
    return;
  }
  // Never cache the /predict or /chat API - always go to network for fresh results
  if (event.request.url.includes("/predict") || event.request.url.includes("/chat")) {
    return;
  }
  event.respondWith(
    caches.match(event.request).then((cached) => cached || fetch(event.request))
  );
});
