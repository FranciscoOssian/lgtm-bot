"use client";
import { useState } from "react";
import { api, S } from "@/lib/api";
import { msgOf } from "@/lib/ui";

/** Approvals waiting on the user: amber, the loudest thing on screen. Shows the exact command, two buttons. */
export default function NeedsYou({ items, onDone, flat }: { items: S["PendingApproval"][]; onDone: () => void; flat?: boolean }) {
  const [err, setErr] = useState<string | null>(null);
  const decide = async (a: S["PendingApproval"], d: "allow" | "deny") => {
    try { await api.post("/api/runs/{rid}/approvals/{call_id}", { path: { rid: a.run_id, call_id: a.id }, json: { decision: d } }); onDone(); } catch (e) { setErr(msgOf(e)); }
  };
  if (!items.length) return null;
  return (
    <section className={flat ? "" : "xneeds"} aria-label="Needs you">
      {items.map((a) => (
        <div key={a.id} className="xneed">
          <span className="xmain"><span className="xt">{a.name}</span><span className="xs clip">{a.title}{a.unattended ? " · working on its own" : ""}</span><code>{a.args}</code></span>
          <span className="xbtns"><button className="btn primary" onClick={() => decide(a, "allow")}>Approve</button><button className="btn" onClick={() => decide(a, "deny")}>Decline</button></span>
        </div>
      ))}
      {err && <div className="banner" role="alert">{err}</div>}
    </section>
  );
}
