"use client";
import { useState } from "react";
import { ago } from "@/lib/api";
import { Err, Page, useGet } from "@/lib/ui";

const TONE: Record<string, string> = { provider_error: "err", approval: "wait", run_start: "run", run_end: "ok", task_run_end: "ok", task_run_start: "run" };

export default function Activity() {
  const { data, error } = useGet("/api/events", { query: { limit: 300 } }, 4000);
  const [f, setF] = useState("");
  const types = Array.from(new Set(data?.map((e) => e.type) ?? []));
  const rows = data?.filter((e) => !f || e.type === f);
  return (
    <Page title="Activity" sub="What the agent is doing and why: model calls, routing decisions, tool calls, approvals, memory use, background runs." actions={
      <select className="sel" aria-label="Filter events" value={f} onChange={(e) => setF(e.target.value)}><option value="">All events</option>{types.map((t) => <option key={t}>{t}</option>)}</select>}>
      <Err msg={error} />
      <div className="inset">{rows?.map((e) => (
        <div key={e.id} className="irow ev" style={{ borderBottom: 0 }}>
          <span className={"pill " + (TONE[e.type] ?? "")}>{e.type.replaceAll("_", " ")}</span>
          <div className="grow"><span className="muted small">{e.scope_type}</span>
            <div className="small muted clip">{Object.entries(e.payload ?? {}).map(([k, v]) => `${k}=${typeof v === "object" ? JSON.stringify(v) : v}`).join("  ")}</div></div>
          <span className="muted small">{ago(e.ts)}</span></div>))}
        {rows?.length === 0 && <div className="irow muted">No activity yet.</div>}</div>
    </Page>
  );
}
