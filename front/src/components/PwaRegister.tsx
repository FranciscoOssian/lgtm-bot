"use client";
import { useEffect } from "react";
import { dropServerSubscription, enablePush, pushSupported } from "@/lib/push";

/** Registers the minimal service worker (installability + offline page + push). Needs HTTPS or localhost.
 *  Also keeps the server's copy of this device's push subscription fresh: if the browser rotated it, re-register. */
export default function PwaRegister() {
  useEffect(() => {
    if (!("serviceWorker" in navigator)) return;
    navigator.serviceWorker.register("/sw.js").catch(() => {});
    if (!pushSupported()) return;
    const sync = async () => {
      try {
        await enablePush(true);  // re-registers this device's existing subscription on the server (no prompt)
      } catch { /* best effort; Settings → Agent shows the state */ }
    };
    sync();
    const onVis = () => { if (document.visibilityState === "visible") sync(); };
    // Browsers drop push subscriptions when permission is revoked or site data is cleared, without telling the server.
    // When the tab is hidden/closed, ask the browser for the current subscription: if it is gone, remove the server copy.
    const onHide = () => {
      navigator.serviceWorker.ready
        .then((r) => r.pushManager.getSubscription())
        .then((sub) => { if (!sub) dropServerSubscription(); })
        .catch(() => {});
    };
    const onVisHide = () => { if (document.visibilityState === "hidden") onHide(); };
    document.addEventListener("visibilitychange", onVis);
    document.addEventListener("visibilitychange", onVisHide);
    window.addEventListener("pagehide", onHide);
    const onMsg = (e: MessageEvent) => { if (e.data?.type === "pushsubscriptionchange") sync(); };
    navigator.serviceWorker.addEventListener("message", onMsg);
    return () => { document.removeEventListener("visibilitychange", onVis); document.removeEventListener("visibilitychange", onVisHide); window.removeEventListener("pagehide", onHide); navigator.serviceWorker.removeEventListener("message", onMsg); };
  }, []);
  return null;
}
