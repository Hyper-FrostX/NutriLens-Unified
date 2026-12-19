const BUILD_ASSETS = /* BUILD_ASSETS */ [];
const CACHE_VERSION = "v3-BUILD_ID";
const SHELL_CACHE = `nutrilens-shell-${CACHE_VERSION}`;
const ASSET_CACHE = `nutrilens-assets-${CACHE_VERSION}`;
const ACTIVE_CACHES = new Set([SHELL_CACHE, ASSET_CACHE]);

const PRECACHE_URLS = [
  "/manifest.webmanifest",
  "/favicon.svg",
  "/icons.svg",
  "/pwa-192x192.png",
  "/pwa-512x512.png",
  "/apple-touch-icon.png",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    Promise.all([
      caches.open(ASSET_CACHE).then((cache) => cache.addAll(
        BUILD_ASSETS.map((url) => new Request(url, { cache: "reload" }))
      )),
      caches.open(SHELL_CACHE).then(async (cache) => {
        await cache.add(new Request("/", { cache: "reload" }));
        await Promise.allSettled(
          PRECACHE_URLS.map((url) => cache.add(new Request(url, { cache: "reload" })))
        );
      }),
    ]).then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => {
        // A tab open during an upgrade may still import a lazy chunk from its previous build.
        const previousAssets = keys.filter((key) => key.startsWith("nutrilens-assets-") && key !== ASSET_CACHE).at(-1);
        return Promise.all(
          keys
            .filter((key) => key.startsWith("nutrilens-") && !ACTIVE_CACHES.has(key) && key !== previousAssets)
            .map((key) => caches.delete(key))
        );
      })
      .then(() => self.clients.claim())
  );
});

self.addEventListener("message", (event) => {
  if (event.data?.type === "SKIP_WAITING") {
    self.skipWaiting();
  }
});

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") return;

  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;

  // Never cache API, media, or Vite dev/HMR endpoints.
  if (
    /^\/(?:api|media)(?:\/|$)/.test(url.pathname) ||
    url.pathname.startsWith("/@") ||
    url.pathname.startsWith("/src/")
  ) {
    return;
  }

  // App shell navigations: network-first with offline fallback to cached "/".
  if (request.mode === "navigate") {
    event.respondWith(
      fetch(request).catch(async () => {
        const cached = await (await caches.open(SHELL_CACHE)).match("/");
        return cached || Response.error();
      })
    );
    return;
  }

  // Hashed Vite assets: cache-first.
  if (url.pathname.startsWith("/assets/")) {
    event.respondWith(
      caches.match(request).then(
        (cached) =>
          cached ||
          fetch(request).then((response) => {
            if (response.ok) {
              const copy = response.clone();
              caches.open(ASSET_CACHE).then((cache) => cache.put(request, copy));
            }
            return response;
          })
      )
    );
    return;
  }

  // Icons, manifest, samples: stale-while-revalidate.
  event.respondWith(
    caches.match(request).then((cached) => {
      const networkFetch = fetch(request)
        .then((response) => {
          if (response.ok) {
            const copy = response.clone();
            caches.open(SHELL_CACHE).then((cache) => cache.put(request, copy));
          }
          return response;
        })
        .catch(() => cached);
      return cached || networkFetch;
    })
  );
});
