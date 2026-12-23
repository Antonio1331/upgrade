(() => {
  const csrf = () =>
    document.cookie
      .split("; ")
      .find((s) => s.startsWith("csrftoken="))
      ?.slice(10) || "";

  function urlBase64ToUint8Array(base64String) {
    const padding = "=".repeat((4 - (base64String.length % 4)) % 4);
    const base64 = (base64String + padding).replace(/-/g, "+").replace(/_/g, "/");
    const rawData = window.atob(base64);
    const outputArray = new Uint8Array(rawData.length);
    for (let i = 0; i < rawData.length; ++i) {
      outputArray[i] = rawData.charCodeAt(i);
    }
    return outputArray;
  }

  let swRegPromise = null;
  function getRegistration() {
    if (!("serviceWorker" in navigator)) return Promise.resolve(null);
    if (!swRegPromise) {
      swRegPromise = navigator.serviceWorker
        .register("/sw.js", { scope: "/" })
        .catch(() => null);
    }
    return swRegPromise;
  }

  async function getState() {
    const supported =
      "Notification" in window &&
      "serviceWorker" in navigator &&
      "PushManager" in window;
    if (!supported) {
      return { supported: false, permission: "unsupported", subscribed: false };
    }
    const permission = Notification.permission;
    const reg = await getRegistration();
    const sub = reg ? await reg.pushManager.getSubscription().catch(() => null) : null;
    return { supported: true, permission, subscribed: Boolean(sub), subscription: sub };
  }

  async function subscribe(vapidPublicKey) {
    if (!("Notification" in window) || !("serviceWorker" in navigator)) {
      return { ok: false, reason: "unsupported" };
    }
    const permission =
      Notification.permission === "granted"
        ? "granted"
        : await Notification.requestPermission();
    if (permission !== "granted") {
      return { ok: false, reason: permission };
    }
    const reg = await getRegistration();
    if (!reg || !reg.pushManager || !vapidPublicKey) {
      return { ok: false, reason: "no_vapid" };
    }
    let sub = await reg.pushManager.getSubscription();
    if (!sub) {
      sub = await reg.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: urlBase64ToUint8Array(vapidPublicKey),
      });
    }
    const json = sub.toJSON();
    const resp = await fetch("/api/push/subscribe", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": csrf(),
      },
      body: JSON.stringify({
        endpoint: json.endpoint,
        keys: json.keys,
      }),
    });
    if (!resp.ok) return { ok: false, reason: "server" };
    return { ok: true, permission: "granted", subscribed: true };
  }

  async function unsubscribe() {
    const reg = await getRegistration();
    if (!reg || !reg.pushManager) return { ok: true, subscribed: false };
    const sub = await reg.pushManager.getSubscription();
    if (sub) {
      await fetch("/api/push/unsubscribe", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": csrf(),
        },
        body: JSON.stringify({ endpoint: sub.endpoint }),
      }).catch(() => null);
      await sub.unsubscribe().catch(() => null);
    }
    return { ok: true, subscribed: false };
  }

  if ("serviceWorker" in navigator) {
    getRegistration();
    navigator.serviceWorker.addEventListener("message", (event) => {
      if (event.data && event.data.type === "erp:navigate" && event.data.url) {
        window.dispatchEvent(
          new CustomEvent("erp:push-navigate", { detail: { url: event.data.url } }),
        );
      }
    });
  }

  window.erpPush = { getState, subscribe, unsubscribe };
})();
