"use client";
/** Web Push on this device: feature detection, permission, subscribe/unsubscribe through the BFF. */
import { api } from "./api/client";

export const pushSupported = (): boolean =>
  typeof window !== "undefined" && "serviceWorker" in navigator && "PushManager" in window && "Notification" in window && window.isSecureContext;

export function permission(): NotificationPermission | "unsupported" {
  return pushSupported() ? Notification.permission : "unsupported";
}

/** The VAPID public key is base64url; PushManager wants bytes. */
export function urlBase64ToUint8Array(base64: string): Uint8Array {
  const pad = "=".repeat((4 - (base64.length % 4)) % 4);
  const b64 = (base64 + pad).replace(/-/g, "+").replace(/_/g, "/");
  const raw = atob(b64);
  const out = new Uint8Array(raw.length);
  for (let i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i);
  return out;
}

async function reg(): Promise<ServiceWorkerRegistration> {
  const r = await navigator.serviceWorker.ready;
  if (!r.active) throw new Error("Service worker is not active");
  return r;
}

async function currentSub(): Promise<PushSubscription | null> {
  return (await reg()).pushManager.getSubscription();
}

/** Stable per-browser-profile id (localStorage is per origin, so a new deployment address starts fresh). */
function deviceId(): string {
  const KEY = "push.device.v1";
  try {
    let id = localStorage.getItem(KEY);
    if (!id) {
      id = typeof crypto !== "undefined" && "randomUUID" in crypto ? crypto.randomUUID() : `dev-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
      localStorage.setItem(KEY, id);
    }
    return id;
  } catch { return ""; }
}

/** Ask for permission (only from a user gesture) and subscribe this device with the server's VAPID key.
 *  `refresh` (used by the background sync) skips the permission prompt: it only re-registers an existing subscription. */
export async function enablePush(refresh = false): Promise<void> {
  if (!pushSupported()) throw new Error("Push is not supported in this browser");
  if (!refresh) {
    const perm = await Notification.requestPermission();
    if (perm !== "granted") throw new Error(perm === "denied" ? "Notifications are blocked in the browser settings" : "Permission was not granted");
  } else if (Notification.permission !== "granted") {
    return;
  }
  const cfg = await api.get("/api/push/config");
  if (!cfg.enabled || !cfg.public_key) throw new Error("Web Push is not configured on the server");
  const r = await reg();
  let sub = await r.pushManager.getSubscription();
  if (!sub && refresh) return;
  if (!sub) sub = await r.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: urlBase64ToUint8Array(cfg.public_key) as BufferSource });
  const j = sub.toJSON();
  if (!j.endpoint || !j.keys?.p256dh || !j.keys?.auth) throw new Error("The browser returned an incomplete subscription");
  await api.post("/api/push/subscribe", { json: { endpoint: j.endpoint, keys: { p256dh: j.keys.p256dh, auth: j.keys.auth }, label: deviceLabel(), user_agent: navigator.userAgent.slice(0, 300), origin: window.location.origin, device_id: deviceId() } });
}

/** Stop notifications on this device: unsubscribe in the browser and delete the subscription on the server. */
export async function disablePush(): Promise<void> {
  const sub = await currentSub();
  if (!sub) return;
  const endpoint = sub.endpoint;
  try { await sub.unsubscribe(); } catch { /* already gone */ }
  await api.delete("/api/push/subscribe", { query: { endpoint } }).catch(() => {});
}

/** Is THIS device subscribed? Checks the browser subscription and asks the server about this device's endpoint
 *  (`subscribed`), never the global device count: another device being subscribed says nothing about this one. */
export async function isSubscribed(): Promise<boolean> {
  if (!pushSupported() || Notification.permission !== "granted") return false;
  try {
    const sub = await currentSub();
    if (!sub) return false;
    const cfg = await api.get("/api/push/config", { query: { endpoint: sub.endpoint } });
    return cfg.subscribed === true;
  } catch {
    return false;
  }
}

/** Best-effort removal of this device's server subscription when the page is hidden/closed (sendBeacon survives the unload). */
export function dropServerSubscription(): void {
  if (!pushSupported()) return;
  navigator.serviceWorker.ready
    .then((r) => r.pushManager.getSubscription())
    .then((sub) => {
      if (!sub) return;
      const body = JSON.stringify({ endpoint: sub.endpoint });
      if (navigator.sendBeacon?.("/api/push/unsubscribe", new Blob([body], { type: "application/json" }))) return;
      void fetch("/api/push/unsubscribe", { method: "POST", headers: { "Content-Type": "application/json" }, body, keepalive: true }).catch(() => {});
    })
    .catch(() => {});
}

export function deviceLabel(): string {
  const ua = navigator.userAgent;
  const ios = /iPhone|iPad|iPod/.test(ua), android = /Android/.test(ua), mobile = ios || android || /Mobile/.test(ua);
  const os = ios ? "iOS" : android ? "Android" : /Mac/.test(ua) ? "macOS" : /Windows/.test(ua) ? "Windows" : /Linux/.test(ua) ? "Linux" : "Device";
  const standalone = matchMedia("(display-mode: standalone)").matches || (navigator as Navigator & { standalone?: boolean }).standalone === true;
  return `${os} · ${standalone ? "installed app" : mobile ? "browser" : "desktop"}`;
}

export async function sendTestPush(): Promise<{ sent: number; failed: number; removed: number; errors?: string[] }> {
  const r = await api.post("/api/push/test");
  return { sent: r.sent ?? 0, failed: r.failed ?? 0, removed: r.removed ?? 0, errors: r.errors };
}
