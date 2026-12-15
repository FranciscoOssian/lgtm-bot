"use client";
import Link from "next/link";
import { useState } from "react";
import { ago, api, S, tz } from "@/lib/api";
import { Err, F, msgOf, Page, useGet } from "@/lib/ui";

const PRESETS: [string, string][] = [["Every day at 8:00", "0 8 * * *"], ["Weekdays at 9:00", "0 9 * * 1-5"], ["Every Monday 9:00", "0 9 * * 1"], ["Every hour", "0 * * * *"], ["Custom…", ""]];
type Form = { title: string; prompt: string; kind: "preset" | "once" | "manual"; preset: string; cron: string; run_at: string; deliver: string; max_iterations: number; token_budget: number };
const blank = (): Form => ({ title: "", prompt: "", kind: "preset", preset: PRESETS[0][1], cron: "", run_at: "", deliver: "main", max_iterations: 15, token_budget: 150000 });

export default function Scheduled() {
  const { data, reload } = useGet("/api/tasks", undefined, 5000);
  const [f, setF] = useState<Form>(blank());
  const [adv, setAdv] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [runs, setRuns] = useState<S["TaskRunOut"][]>([]);
  const run = async (fn: () => Promise<unknown>) => { try { setErr(null); await fn(); reload(); } catch (e) { setErr(msgOf(e)); } };
  const create = () => run(async () => {
    const base = { title: f.title, prompt: f.prompt, deliver: f.deliver, timezone: tz(), max_iterations: f.max_iterations, token_budget: f.token_budget, enabled: true } as S["TaskIn"];
    if (f.kind === "once") Object.assign(base, { trigger_type: "once", run_at: new Date(f.run_at).toISOString() });
    else if (f.kind === "manual") base.trigger_type = "manual";
    else Object.assign(base, { trigger_type: "cron", cron: f.preset || f.cron });
    await api.post("/api/tasks", { json: base }); setF(blank());
  });
  const toggle = (t: S["TaskOut"]) => run(() => api.put("/api/tasks/{tid}", { path: { tid: t.id }, json: {
    title: t.title, prompt: t.prompt, trigger_type: t.trigger_type, cron: t.cron, run_at: t.run_at, interval_seconds: t.interval_seconds, timezone: t.timezone,
    deliver: t.deliver, max_iterations: t.max_iterations, token_budget: t.token_budget, model_config_id: t.model_config_id, enabled: !t.enabled } as S["TaskIn"] }));
  const human = (t: S["TaskOut"]) => t.cron ? (PRESETS.find((p) => p[1] === t.cron)?.[0] ?? `cron ${t.cron}`) + ` (${t.timezone})` : t.trigger_type === "once" ? "one time" : t.interval_seconds ? `every ${t.interval_seconds}s` : t.trigger_type;

  return (
    <Page title="Scheduled" sub="Work your agent does on its own, at the times you choose. It keeps running when this tab is closed. When something needs approval, it waits for you in the Inbox.">
      <Err msg={err} />
      <section className="list">
        {data?.map((t) => (
          <div key={t.id} className="card">
            <div className="item">
              <div className="grow"><b>{t.title}</b> {!t.enabled && <span className="pill">paused</span>} {t.status === "running" && <span className="pill run">running</span>} {t.status === "failed" && <span className="pill err">failed</span>}
                <div className="muted small">{human(t)} · next {t.next_run_at ? ago(t.next_run_at) : "—"} · last {ago(t.last_run_at)} · posts to {t.deliver === "main" ? "main thread" : "inbox"}{t.failures ? ` · ${t.failures} failures` : ""}</div>
                {t.webhook_path && <div className="small">Webhook: <code className="inline">POST {t.webhook_path}</code></div>}</div>
              <div className="row wrap">
                <button className="btn sm" onClick={() => run(() => api.post("/api/tasks/{tid}/run", { path: { tid: t.id } }))}>Run now</button>
                <button className="btn sm" onClick={async () => { if (open === t.id) { setOpen(null); return; } setOpen(t.id); setRuns(await api.get("/api/tasks/{tid}/runs", { path: { tid: t.id } }).catch(() => [])); }}>History</button>
                <button className="btn sm" onClick={() => toggle(t)}>{t.enabled ? "Pause" : "Resume"}</button>
                <button className="btn danger sm" onClick={() => confirm("Delete this scheduled task?") && run(() => api.delete("/api/tasks/{tid}", { path: { tid: t.id } }))}>Delete</button>
              </div>
            </div>
            <div className="muted small clip">{t.prompt}</div>
            {open === t.id && <div className="runs">{runs.length === 0 && <div className="muted">No runs yet.</div>}{runs.map((r) => (
              <div key={r.id} className="run"><span className={"pill " + r.status}>{r.status.replaceAll("_", " ")}</span> <span className="muted small">{ago(r.started_at)}</span>
                {r.conversation_id && <Link href={`/c/${r.conversation_id}`} className="small"> see how it worked →</Link>}
                <div className="pre small">{r.error ?? r.output}</div></div>))}</div>}
          </div>
        ))}
        {data?.length === 0 && <div className="muted">Nothing scheduled yet. You can also just tell the agent: “every weekday at 8, prepare my briefing”.</div>}
      </section>
      <section className="card">
        <h3>New scheduled task</h3>
        <div className="form">
          <F label="Name"><input value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} placeholder="Weekly review" /></F>
          <F label="When"><select value={f.kind === "preset" ? f.preset : f.kind} onChange={(e) => { const v = e.target.value; if (v === "once" || v === "manual") setF({ ...f, kind: v }); else setF({ ...f, kind: "preset", preset: v }); }}>
            {PRESETS.map(([l, c]) => <option key={l} value={c}>{l}</option>)}<option value="once">One time…</option><option value="manual">Only when I ask</option></select></F>
          {f.kind === "preset" && f.preset === "" && <F label="Cron" hint={`5 fields, in your timezone (${tz()})`}><input value={f.cron} onChange={(e) => setF({ ...f, cron: e.target.value })} placeholder="0 11 * * 1-5" /></F>}
          {f.kind === "once" && <F label="Date and time"><input type="datetime-local" value={f.run_at} onChange={(e) => setF({ ...f, run_at: e.target.value })} /></F>}
          <F label="Post result to"><select value={f.deliver} onChange={(e) => setF({ ...f, deliver: e.target.value })}><option value="main">Main thread</option><option value="inbox">Inbox only</option></select></F>
        </div>
        <F label="What should it do?"><textarea rows={3} value={f.prompt} onChange={(e) => setF({ ...f, prompt: e.target.value })} placeholder="Check my calendar for the week and draft a plan. Flag conflicts." /></F>
        <button className="btn sm" style={{ marginTop: 8 }} onClick={() => setAdv(!adv)}>{adv ? "Hide" : "Show"} limits</button>
        {adv && <div className="form"><F label="Max steps"><input type="number" inputMode="numeric" value={f.max_iterations} onChange={(e) => setF({ ...f, max_iterations: +e.target.value })} /></F><F label="Token budget"><input type="number" inputMode="numeric" value={f.token_budget} onChange={(e) => setF({ ...f, token_budget: +e.target.value })} /></F></div>}
        <div style={{ marginTop: 10 }}><button className="btn primary" disabled={!f.title || !f.prompt || (f.kind === "once" && !f.run_at) || (f.kind === "preset" && !f.preset && !f.cron)} onClick={create}>Schedule</button></div>
      </section>
    </Page>
  );
}
