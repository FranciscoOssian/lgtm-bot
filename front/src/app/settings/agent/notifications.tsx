"use client";
import { useCallback, useEffect, useState } from "react";
import { Group, Row } from "@/components/ui/List";
import Switch from "@/components/ui/Switch";
import Icon from "@/components/Icons";
import { api } from "@/lib/api";
import { Err, msgOf, useGet } from "@/lib/ui";
import { disablePush, enablePush, isSubscribed, permission, pushSupported, sendTestPush } from "@/lib/push";

/** Web Push: enable/disable on this device, show the state honestly, send a test. */
export default function PushNotifications() {
  const cfg = useGet("/api/push/config");
  const [supported, setSupported] = useState<boolean | null>(null);
  const [perm, setPerm] = useState<NotificationPermission | "unsupported">("default");
  const [on, setOn] = useState(false);
  const [busy, setBusy] = useState(false), [err, setErr] = useState<string | null>(null), [note, setNote] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    setSupported(pushSupported());
    setPerm(permission());
    setOn(await isSubscribed());
    cfg.reload();
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { refresh(); }, [refresh]);

  const toggle = async (v: boolean) => {
    setErr(null); setNote(null); setBusy(true);
    try {
      if (v) { await enablePush(); setNote("Notifications enabled on this device."); }
      else { await disablePush(); setNote("Notifications turned off on this device."); }
      await refresh();
    } catch (e) { setErr(msgOf(e)); await refresh(); }
    finally { setBusy(false); }
  };
  const test = async () => {
    setErr(null); setNote(null); setBusy(true);
    try {
      const r = await sendTestPush();
      const parts: string[] = [];
      if (r.sent) parts.push(`sent to ${r.sent} ${r.sent === 1 ? "device" : "devices"}`);
      if (r.removed) parts.push(`${r.removed} stale ${r.removed === 1 ? "subscription" : "subscriptions"} removed`);
      if (r.failed) parts.push(`${r.failed} failed`);
      setNote(parts.length ? `Test ${parts.join(" · ")}.` : "The test could not be delivered.");
      await refresh();
    } catch (e) { setErr(msgOf(e)); }
    finally { setBusy(false); }
  };

  const disabled = busy || supported === null || cfg.data === null || !cfg.data?.enabled;
  const sub =
    supported === false ? "Not supported in this browser (needs HTTPS, a service worker and PushManager)."
    : cfg.data && !cfg.data.enabled ? "Web Push is not configured on the server (VAPID keys)."
    : perm === "denied" ? "Blocked in the browser settings. Allow notifications for this site, then try again."
    : on ? "This device receives notifications when the app is in the background or closed."
    : perm === "granted" ? "Notifications are allowed in the browser but this device is not registered on the server. Turn it on to register it again."
    : "Off on this device. Enable to get notifications when the app is closed.";
  const state = supported === false ? "unsupported" : cfg.data && !cfg.data.enabled ? "unconfigured" : perm === "denied" ? "denied" : on ? "on" : "off";

  return (
    <>
      <Err msg={err} />
      {note && <div className="xnote"><Icon n="bell" /><span>{note}</span></div>}
      <Group>
        <Row icon="bell" title="Push notifications" sub={sub} right={<Switch checked={on} onChange={toggle} label="Push notifications on this device" disabled={disabled} />} />
        {on && supported && (
          <Row icon="zap" title="Send a test" sub={busy ? "Sending…" : "Sends a test notification to every registered device"} onClick={busy ? undefined : test} chev />
        )}
      </Group>
      {state === "unsupported" && <div className="xnote"><Icon n="alert" /><span>On iPhone, push needs the app installed on the Home Screen (iOS 16.4+) and opened from there. On Android and desktop, any Chromium-based browser works.</span></div>}
      {state === "denied" && <div className="xnote"><Icon n="alert" /><span>Clear the block in the browser&apos;s site settings for this page, then come back and enable again.</span></div>}
      {state === "unconfigured" && <div className="xnote"><Icon n="alert" /><span>Ask the server operator to run ./setup.sh (or set VAPID_PUBLIC_KEY and VAPID_PRIVATE_KEY) and restart the stack.</span></div>}
    </>
  );
}
