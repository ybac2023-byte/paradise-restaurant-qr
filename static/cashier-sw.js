/* Paradise phone cashier — service worker (served at /cashier/sw.js, scope /cashier).
   Network only: orders, stock and waiter calls must always be live, so nothing is cached.
   It exists so Android can install the app and so alerts can raise system notifications. */
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", event => event.waitUntil(self.clients.claim()));
self.addEventListener("fetch", () => { /* pass-through: let the browser hit the network */ });

self.addEventListener("notificationclick", event => {
  event.notification.close();
  const tab = (event.notification.data && event.notification.data.tab) || "orders";
  event.waitUntil((async () => {
    const all = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    for (const c of all) {
      if (new URL(c.url).pathname.startsWith("/cashier")) { await c.focus(); return; }
    }
    await self.clients.openWindow(`/cashier#${tab}`);
  })());
});
