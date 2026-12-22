"use client";
import { motion } from "motion/react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import Icon from "@/components/Icons";
import Tile from "@/components/ui/Tile";
import { api } from "@/lib/api";
import { pending, queueResume, takeComposioPending } from "@/lib/oauth/signin";

/** The service sends the browser here after sign-in. Hand the code to the back-end (through the proxy), then go back to where you were. */
export default function OAuthCallback() {
  const router = useRouter();
  const [st, setSt] = useState<{ phase: "busy" | "ok" | "err"; name: string; text: string; back: string }>({ phase: "busy", name: "", text: "Finishing sign-in…", back: "/connectors" });
  const once = useRef(false);
  useEffect(() => {
    if (once.current) return; once.current = true;
    const q = new URLSearchParams(window.location.search), p = pending(), cp = takeComposioPending();
    const name = p?.name ?? cp?.name ?? "", back = p?.back ?? cp?.back ?? "/connectors";
    if (!p && cp) {
      // hosted Composio Connect Link: ask the back-end to confirm the connection with Composio
      window.history.replaceState(null, "", "/oauth/callback");
      setSt({ phase: "busy", name, text: "Confirming with Composio…", back });
      const finish = (tries: number): Promise<void> =>
        api.post("/api/integrations/connect/finish", { json: { pending_id: cp.pending_id } }).then((r) => {
          if (r.status === "connected") {
            const n = r.connection?.name ?? name;
            setSt({ phase: "ok", name: n, back, text: `${n} is connected` });
            if (cp.resume) queueResume(back, cp.resume);
            setTimeout(() => router.replace(back), 1400);
          } else if (r.status === "pending" && tries > 0) {
            setTimeout(() => { finish(tries - 1).catch((e) => setSt({ phase: "err", name, back, text: e instanceof Error ? e.message : String(e) })); }, 1500);
          } else if (r.status === "pending") {
            setSt({ phase: "err", name, back, text: "Composio is still confirming the connection. Try again from Connectors." });
          } else {
            setSt({ phase: "err", name, back, text: r.error ?? "Signed in, but couldn't connect." });
          }
        });
      finish(4).catch((e) => setSt({ phase: "err", name, back, text: e instanceof Error ? e.message : String(e) }));
      return;
    }
    const state = q.get("state");
    if (!state) { setSt({ phase: "err", name, text: "This page opens after signing in to a service. Nothing to finish here.", back }); return; }
    window.history.replaceState(null, "", "/oauth/callback");   // the code is single-use: don't leave it in the address bar or history
    api.post("/api/oauth/finish", { json: { state, code: q.get("code"), error: q.get("error") } })
      .then((s) => {
        const ok = s.status === "connected";
        setSt({ phase: ok ? "ok" : "err", name: s.name, back, text: ok ? `${s.name} is connected · ${s.tools.length === 1 ? "1 tool" : s.tools.length + " tools"}` : s.last_error ?? "Signed in, but couldn't connect." });
        if (ok && p?.resume) queueResume(back, p.resume);
        if (ok) setTimeout(() => router.replace(back), 1400);
      })
      .catch((e) => setSt({ phase: "err", name, back, text: e instanceof Error ? e.message : String(e) }));
  }, [router]);

  return (
    <div className="oa-wrap">
      <motion.div className="oa-card" initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.3, ease: [0.16, 1, 0.3, 1] }} aria-live="polite">
        <Tile icon={st.phase === "busy" ? "spin" : st.phase === "ok" ? "check" : "alert"} tone={st.phase === "ok" ? "ok" : st.phase === "err" ? "err" : undefined} size={72} />
        <h1>{st.phase === "busy" ? (st.name ? `Signing in to ${st.name}` : "Signing in") : st.phase === "ok" ? "Connected" : "Sign-in didn't finish"}</h1>
        <p className="muted">{st.text}</p>
        {st.phase === "err" && <Link className="btn" href={st.back}><Icon n="back" size={16} /> Back to the app</Link>}
      </motion.div>
    </div>
  );
}
