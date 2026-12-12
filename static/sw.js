/* guikit-todo service worker: cache the app shell for install/offline
   launches. API calls always go to the network (data stays live). */
var CACHE = "guikit-todo-v10";
var SHELL = [
  "/",
  "/manifest.webmanifest",
  "/icons/icon-192.png",
  "/icons/icon-512.png",
  "/icons/icon-maskable-512.png",
  "/icons/apple-touch-icon.png",
  "/vendor/webawesome/webawesome.loader.js",
  "/vendor/webawesome/styles/themes/default.css",
  "/vendor/webawesome/styles/color/palettes/default.css",
];

self.addEventListener("install", function (e) {
  e.waitUntil(
    caches
      .open(CACHE)
      .then(function (cache) {
        return cache.addAll(SHELL);
      })
      .then(function () {
        return self.skipWaiting();
      }),
  );
});

self.addEventListener("activate", function (e) {
  e.waitUntil(
    caches
      .keys()
      .then(function (keys) {
        return Promise.all(
          keys
            .filter(function (k) {
              return k !== CACHE;
            })
            .map(function (k) {
              return caches.delete(k);
            }),
        );
      })
      .then(function () {
        return self.clients.claim();
      }),
  );
});

self.addEventListener("fetch", function (e) {
  var url = new URL(e.request.url);
  if (e.request.method !== "GET") return;
  if (url.pathname.indexOf("/api/") === 0) return; // live data, never cached

  if (url.origin !== location.origin) {
    // Web Awesome / fonts CDNs: cache-first so repeat visits work offline.
    e.respondWith(
      caches.match(e.request).then(function (hit) {
        return (
          hit ||
          fetch(e.request)
            .then(function (res) {
              if (!res.ok) return res;
              var copy = res.clone();
              caches
                .open(CACHE)
                .then(function (cache) {
                  cache.put(e.request, copy);
                })
                .catch(function () {});
              return res;
            })
            .catch(function () {
              return hit;
            })
        );
      }),
    );
    return;
  }

  if (e.request.mode === "navigate") {
    // Network-first for the page itself so deploys show up immediately,
    // falling back to the cached shell when offline.
    e.respondWith(
      fetch(e.request)
        .then(function (res) {
          if (!res.ok) return res;
          var copy = res.clone();
          caches
            .open(CACHE)
            .then(function (cache) {
              cache.put("/", copy);
            })
            .catch(function () {});
          return res;
        })
        .catch(function () {
          return caches.match("/");
        }),
    );
    return;
  }

  // Same-origin static assets: cache-first, refresh in background.
  e.respondWith(
    caches.match(e.request).then(function (hit) {
      var network = fetch(e.request)
        .then(function (res) {
          if (!res.ok) return res;
          var copy = res.clone();
          caches
            .open(CACHE)
            .then(function (cache) {
              cache.put(e.request, copy);
            })
            .catch(function () {});
          return res;
        })
        .catch(function () {
          return hit;
        });
      return hit || network;
    }),
  );
});
