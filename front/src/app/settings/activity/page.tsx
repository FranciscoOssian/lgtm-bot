"use client";
import { useMemo, useState } from "react";
import Icon from "@/components/Icons";
import Bar from "@/components/ui/Bar";
import Chips from "@/components/ui/Chips";
import { Group, Row } from "@/components/ui/List";
import Sheet from "@/components/ui/Sheet";
import CountUp from "@/components/ui/CountUp";
import { ago, fmtCost } from "@/lib/api";
import { Err, useGet } from "@/lib/ui";
import { SetHead } from "../parts";

const compact = (n: number) => new Intl.NumberFormat("en", { notation: "compact", maximumFractionDigits: 1 }).format(n);
type Tone = "run" | "ok" | "err" | "wait" | "";
const EV: Record<string, [string, string, Tone]> = {
  run_start: ["Started working", "play", "run"], run_end: ["Finished", "check", "ok"], task_run_start: ["Task started", "clock", "run"], task_run_end: ["Task finished", "check", "ok"],
  approval: ["Asked for approval", "hand", "wait"], provider_error: ["The model failed", "alert", "err"], scheduler_error: ["Scheduler problem", "alert", "err"],
  memory_extraction_error: ["Could not save a memory", "alert", "err"], summary_error: ["Could not summarize", "alert", "err"], routing: ["Picked a model", "gauge", ""],
  model_call: ["Asked the model", "sparkle", ""], memory_retrieval: ["Looked in memory", "brain", ""], memory_extraction: ["Saved to memory", "brain", "ok"], summarized: ["Summarized the chat", "notes", ""],
  tool_call: ["Used a tool", "tool", ""], tool_calls: ["Used tools", "tool", ""],
};
const info = (t: string): [string, string, Tone] => EV[t] ?? [t.replaceAll("_", " "), "pulse", ""];
/** Bounded summary instead of an endless chain: a few kinds with counts; the list behind each opens on demand. */
const KINDS: { key: string; label: string; icon: string; tone: string; match: (t: string) => boolean }[] = [
  { key: "problems", label: "Problems", icon: "alert", tone: "err", match: (t) => info(t)[2] === "err" },
  { key: "runs", label: "Runs", icon: "play", tone: "", match: (t) => t === "run_end" || t === "task_run_end" },
  { key: "tools", label: "Tools used", icon: "tool", tone: "", match: (t) => t === "tool_call" || t === "tool_calls" },
  { key: "approvals", label: "Approvals", icon: "hand", tone: "amber", match: (t) => t === "approval" },
  { key: "memory", label: "Memory", icon: "brain", tone: "", match: (t) => t === "memory_extraction" || t === "memory_retrieval" },
];
const STOP_WORDS: Record<string, string> = { max_iterations: "Hit the step limit", timeout: "Ran out of time", token_budget: "Hit the token budget", cancelled: "Stopped by you", error: "Failed" };
const brief = (e: { payload?: Record<string, unknown> | null }) => { const p = e.payload ?? {}; return String(p.tool ?? p.error ?? p.model ?? p.stop ?? "").slice(0, 80); };
const PERIODS = [{ value: "1", label: "Today" }, { value: "7", label: "7 days" }, { value: "30", label: "30 days" }];

export default function Activity() {
  const [days, setDays] = useState("7");
  const usage = useGet("/api/usage/summary", { query: { days: +days } }, 20000);
  const events = useGet("/api/events", { query: { limit: 500, days: +days } }, 15000);
  const [openKind, setOpenKind] = useState<string | null>(null);
  const u = usage.data;
  const { tot, parts } = useMemo(() => {
    const byName = new Map<string, number>(); let tokens = 0, cost = 0, calls = 0;
    for (const r of u?.by_model ?? []) { const t = r.input + r.output; tokens += t; cost += r.cost; calls += r.calls; byName.set(`${r.model}`, (byName.get(`${r.model}`) ?? 0) + t); }
    const sorted = [...byName].sort((a, b) => b[1] - a[1]);
    const top = sorted.slice(0, 4).map(([k, v]) => ({ key: k, label: k, value: v }));
    const rest = sorted.slice(4).reduce((a, [, v]) => a + v, 0);
    return { tot: { tokens, cost, calls }, parts: rest ? [...top, { key: "other", label: "Other", value: rest }] : top };
  }, [u]);
  const maxDay = Math.max(1, ...(u?.by_day.map((d) => d.tokens) ?? [1]));
  const evs = events.data ?? [];
  const byKind = useMemo(() => Object.fromEntries(KINDS.map((k) => [k.key, evs.filter((e) => k.match(e.type))])) as Record<string, typeof evs>, [evs]);
  const runs = evs.filter((e) => e.type === "run_end").slice(0, 6);
  const kind = KINDS.find((k) => k.key === openKind);

  return (
    <>
      <SetHead title="Activity and usage" />
      <Err msg={usage.error || events.error} />
      <Chips label="Period" value={days} onChange={setDays} options={PERIODS} />
      <section className="xcardbox" style={{ display: "flex", flexDirection: "column", gap: 14 }}>
        <div><div className="xbig xnum"><CountUp value={tot.tokens} format={compact} /></div><span className="xs">tokens · {tot.calls} {tot.calls === 1 ? "call" : "calls"}{tot.cost > 0 ? ` · about ${fmtCost(tot.cost)}` : ""}</span></div>
        {parts.length > 0 && <><Bar parts={parts} total={tot.tokens} /><div className="xleg">{parts.map((p, i) => <span key={p.key}><i className={"s" + (i % 5)} />{p.label} {compact(p.value)}</span>)}</div></>}
        {u && u.by_day.length > 1 && <div className="xdays" aria-hidden>{u.by_day.map((d) => <div key={d.day} title={`${d.day}: ${compact(d.tokens)} tokens`}><i style={{ height: `${Math.max(4, (d.tokens / maxDay) * 100)}%` }} /><span>{d.day.slice(8)}</span></div>)}</div>}
        {u && tot.tokens === 0 && <span className="xs">No model calls in this period.</span>}
      </section>
      {u && u.by_model.length > 0 && (
        <details className="xdisc"><summary><Icon n="layers" />By model<Icon n="down" size={18} /></summary>
          <div><Group>{u.by_model.map((r, i) => <Row key={i} title={r.model} sub={`${r.provider} · ${r.purpose} · ${r.calls} calls`} right={<span className="xs xnum">{compact(r.input + r.output)}{r.cost > 0 ? ` · ${fmtCost(r.cost)}` : ""}</span>} />)}</Group>
            <p className="xhint" style={{ padding: 0 }}>Cost uses the prices you set per model. Providers report usage differently, so treat it as an estimate.</p></div></details>
      )}

      <section className="xsec">
        <header><h2>What it did</h2>{evs.length >= 500 && <span className="xs">latest 500</span>}</header>
        <div className="xkinds">
          {KINDS.map((k) => { const n = byKind[k.key].length; return (
            <button key={k.key} className={"xkind " + k.tone + (n ? "" : " zero")} disabled={!n} onClick={() => setOpenKind(k.key)} aria-label={`${k.label}: ${n}`}>
              <Icon n={k.icon} size={18} /><b className="xnum"><CountUp value={n} format={compact} /></b><span>{k.label}</span>
            </button>); })}
        </div>
        {runs.length > 0 && <Group label="Recent runs">{runs.map((e) => { const st = String(e.payload?.stop ?? "completed"), ok = st === "completed";
          return <Row key={e.id} icon={ok ? "check" : st === "cancelled" ? "pause" : "alert"} tone={ok ? "ok" : st === "cancelled" ? undefined : "err"}
            title={ok ? "Finished" : STOP_WORDS[st] ?? st.replaceAll("_", " ")} sub={`${ago(e.ts)}${e.payload?.input ? ` · ${compact(Number(e.payload.input) + Number(e.payload.output ?? 0))} tokens` : ""}`}
            href={e.scope_type === "conversation" && e.scope_id ? `/c/${e.scope_id}` : undefined} chev={e.scope_type === "conversation"} />; })}</Group>}
        {events.data && evs.length === 0 && <div className="xempty"><Icon n="check" size={26} /><span className="xt">Nothing in this period</span></div>}
      </section>
      <Sheet open={!!openKind} onOpenChange={(o) => !o && setOpenKind(null)} title={kind?.label ?? ""}>
        {kind && <>
          <div className="xsheet-h"><h3>{kind.label}</h3></div>
          <Group>{byKind[kind.key].slice(0, 40).map((e) => { const [label, icon, tone] = info(e.type);
            return <Row key={e.id} icon={icon} tone={tone === "err" ? "err" : tone === "wait" ? "amber" : undefined} title={label} sub={`${ago(e.ts)}${brief(e) ? " · " + brief(e) : ""}`}
              href={e.scope_type === "conversation" && e.scope_id ? `/c/${e.scope_id}` : undefined} chev={e.scope_type === "conversation"} />; })}</Group>
          {byKind[kind.key].length > 40 && <p className="xhint" style={{ padding: 0 }}>Showing the newest 40 of {byKind[kind.key].length}.</p>}
        </>}
      </Sheet>
    </>
  );
}
