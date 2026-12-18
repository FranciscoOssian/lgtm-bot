"use client";
import { useEffect } from "react";
import { api } from "@/lib/api/client";
import { pushSupported } from "@/lib/push";

/** Registers the minimal service worker (installability + offline page + push). Needs HTTPS or localhost.
 *  Also keeps the server's copy of this device's push subscription fresh: if the browser rotated it, re-register. */
export default function PwaRegister() {
  useEffect(() => {
    if (!("serviceWorker" in navigator)) return;
    navigator.serviceWorker.register("/sw.js").catch(() => {});
    if (!pushSupported()) return;
    const sync = async () => {
      try {
        if (Notification.permission !== "granted") return;
        const r = await navigator.serviceWorker.ready;
        const sub = await r.pushManager.getSubscription();
        if (!sub) return;
        const j = sub.toJSON();
        if (!j.endpoint || !j.keys?.p256dh || !j.keys?.auth) return;
        await api.post("/api/push/subscribe", { json: { endpoint: j.endpoint, keys: { p256dh: j.keys.p256dh, auth: j.keys.auth }, label: "", user_agent: navigator.userAgent.slice(0, 300) } });
      } catch { /* best effort; Settings → Agent shows the state */ }
    };
    sync();
    const onVis = () => { if (document.visibilityState === "visible") sync(); };
    document.addEventListener("visibilitychange", onVis);
    const onMsg = (e: MessageEvent) => { if (e.data?.type === "pushsubscriptionchange") sync(); };
    navigator.serviceWorker.addEventListener("message", onMsg);
    return () => { document.removeEventListener("visibilitychange", onVis); navigator.serviceWorker.removeEventListener("message", onMsg); };
  }, []);
  return null;
}
