self.addEventListener("install", (event) => {
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(self.clients.claim());
});

self.addEventListener("push", (event) => {
  let data = {};
  try {
    data = event.data ? event.data.json() : {};
  } catch {
    data = { title: "UPGRADE", body: event.data ? event.data.text() : "" };
  }
  const title = data.title || "Upgrade Languages Academy";
  const options = {
    body: data.body || "",
    icon: "/ui/icon-192.png",
    badge: "/ui/icon-192.png",
    tag: data.id ? "erp-" + data.id : "erp-push",
    data: { url: data.url || "/", id: data.id || null },
  };
  event.waitUntil(self.registration.showNotification(title, options));
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const targetUrl = (event.notification.data && event.notification.data.url) || "/";
  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((clients) => {
      for (const client of clients) {
        if ("focus" in client) {
          client.focus();
          client.postMessage({ type: "erp:navigate", url: targetUrl });
          return;
        }
      }
      if (self.clients.openWindow) {
        const dest = targetUrl.startsWith("#") ? "/" + targetUrl : targetUrl;
        return self.clients.openWindow(dest);
      }
    }),
  );
});
