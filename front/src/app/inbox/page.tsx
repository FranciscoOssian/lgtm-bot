"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { ago, api, S } from "@/lib/api";
import { Err, msgOf, Page, useGet } from "@/lib/ui";

export default function Inbox() {
  const appr = useGet("/api/approvals", undefined, 3000), notes = useGet("/api/notifications", undefined, 8000);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    if (notes.data?.some((n) => !n.read)) { const t = setTimeout(() => api.post("/api/notifications/read").catch(() => {}), 2500); return () => clearTimeout(t); }
  }, [notes.data]);
  const decide = async (a: S["PendingApproval"], d: "allow" | "deny") => {
    try { await api.post("/api/runs/{rid}/approvals/{call_id}", { path: { rid: a.run_id, call_id: a.id }, json: { decision: d } }); appr.reload(); } catch (e) { setErr(msgOf(e)); }
  };
  return (
    <Page title="Inbox" sub="Decisions waiting on you, and what your agent finished while you were away.">
      <Err msg={err} />
      {appr.data && appr.data.length > 0 && (
        <section className="card attn">
          <h3>Needs your approval</h3>
          {appr.data.map((a) => (
            <div key={a.id} className="item">
              <div className="grow"><b>{a.name}</b> <span className="muted small">· {a.title}{a.unattended ? " · background task is waiting" : ""} · {ago(new Date(a.ts * 1000).toISOString())}</span>
                <pre className="pre small" style={{ margin: "4px 0 0", maxHeight: 100, overflow: "auto" }}>{a.args}</pre><Link href={a.where} className="small">Open conversation →</Link></div>
              <div className="row"><button className="btn primary sm" onClick={() => decide(a, "allow")}>Approve</button><button className="btn danger sm" onClick={() => decide(a, "deny")}>Decline</button></div>
            </div>
          ))}
        </section>
      )}
      <section className="inset">
        <div className="irow"><h3 style={{ margin: 0 }}>Updates</h3></div>
        {notes.data?.length === 0 && <div className="irow muted">Nothing yet. Background results, reminders and follow-ups will land here.</div>}
        {notes.data?.map((n) => (
          <Link key={n.id} href={n.link ?? "#"} className="irow" style={{ display: "block", color: "inherit", textDecoration: "none" }}>
            <div className="row between"><b>{n.title}{!n.read && <span style={{ color: "var(--accent)" }}> •</span>}</b><span className="muted small">{ago(n.ts)}</span></div>
            <div className="muted small clip">{n.body}</div>
          </Link>
        ))}
      </section>
    </Page>
  );
}
