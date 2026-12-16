"use client";
import Link from "next/link";
import { useEffect, useId, useState } from "react";
import { motion } from "motion/react";
import Icon from "@/components/Icons";
import Choice from "@/components/ui/Choice";
import Chips from "@/components/ui/Chips";
import { Group, Row } from "@/components/ui/List";
import Sheet from "@/components/ui/Sheet";
import { RunStrip, type RunDot } from "@/components/ui/Trail";
import { ago, api, S, tz } from "@/lib/api";
import { msgOf } from "@/lib/ui";
import { blank, DAYS, Draft, Kind, human, ready, toDraft, toInput } from "./model";

export const dotOf = (r: S["TaskRunOut"]): RunDot => (r.status === "completed" ? "ok" : r.status === "failed" ? "err" : r.status === "cancelled" ? "skip" : "run");

const EFFORT = [
  { value: "quick", title: "Quick", steps: 5, tokens: 40000, dots: 1 },
  { value: "normal", title: "Normal", steps: 15, tokens: 150000, dots: 2 },
  { value: "deep", title: "Deep", steps: 40, tokens: 600000, dots: 3 },
] as const;
const effortOf = (d: Draft) => EFFORT.find((e) => e.steps === d.max_iterations && e.tokens === d.token_budget)?.value ?? null;
const WHEN: { value: Kind; icon: string; title: string }[] = [
  { value: "daily", icon: "repeat", title: "Daily" }, { value: "weekdays", icon: "cal", title: "Weekdays" }, { value: "weekly", icon: "calclock", title: "Weekly" },
  { value: "once", icon: "timer", title: "Once" }, { value: "manual", icon: "hand", title: "On demand" },
];

/** A row of equal tiles; the selection is a fill that slides to the chosen tile. Icon first, one word under it. */
function Tiles<T extends string>({ value, onChange, options, label }: { value: T | null; onChange: (v: T) => void; options: { value: T; icon?: string; title: string; dots?: number }[]; label: string }) {
  const id = useId();
  return (
    <div className="xtiles" role="radiogroup" aria-label={label} style={{ gridTemplateColumns: `repeat(${options.length},minmax(0,1fr))` }}>
      {options.map((o) => (
        <button key={o.value} type="button" role="radio" aria-checked={value === o.value} className={value === o.value ? "on" : ""} onClick={() => onChange(o.value)}>
          {value === o.value && <motion.span layoutId={id} className="bg" transition={{ type: "spring", stiffness: 500, damping: 40 }} />}
          {o.icon && <Icon n={o.icon} size={18} />}
          {o.dots != null && <span className="dots">{[1, 2, 3].map((i) => <i key={i} className={i <= o.dots! ? "f" : ""} />)}</span>}
          <span className="t">{o.title}</span>
        </button>
      ))}
    </div>
  );
}

/** Manual form: what, when, done. Everything else is folded under "More" and explained by its shape, not by paragraphs. */
export function TaskForm({ open, task, seed, onClose, onSaved }: { open: boolean; task: S["TaskOut"] | null; seed?: Partial<Draft>; onClose: () => void; onSaved: () => void }) {
  const [d, setD] = useState<Draft>(blank()), [err, setErr] = useState<string | null>(null), [busy, setBusy] = useState(false);
  useEffect(() => { if (open) { setD(task ? toDraft(task) : { ...blank(), ...seed }); setErr(null); setBusy(false); } }, [open, task, seed]);
  const set = (p: Partial<Draft>) => setD((x) => ({ ...x, ...p }));
  const timed = d.kind === "daily" || d.kind === "weekdays" || d.kind === "weekly";
  const save = async () => {
    setBusy(true); setErr(null);
    try {
      const body = toInput(d, task?.timezone ?? tz(), task?.enabled ?? true);
      if (task) await api.put("/api/tasks/{tid}", { path: { tid: task.id }, json: { ...body, model_config_id: task.model_config_id } });
      else await api.post("/api/tasks", { json: body });
      onSaved(); onClose();
    } catch (e) { setErr(msgOf(e)); setBusy(false); }
  };
  return (
    <Sheet open={open} onOpenChange={(o) => !o && onClose()} title={task ? "Edit task" : "New task"}>
      <div className="xsheet-h"><h3>{task ? "Edit task" : "New task"}</h3></div>
      <textarea rows={3} autoFocus={!task} aria-label="What should it do?" value={d.prompt} onChange={(e) => set({ prompt: e.target.value })} placeholder="What should it do? e.g. Find new remote C# jobs and list the best 5" className="xbox" />
      <Tiles label="When" value={d.kind === "custom" ? null : d.kind} onChange={(v) => set({ kind: v })} options={WHEN} />
      {d.kind === "custom" && <div className="xnote"><Icon n="clock" size={16} /><span>Custom schedule <code className="inline">{d.cron}</code>. Pick one above to replace it.</span></div>}
      {(timed || d.kind === "once") && (
        <div className="xwhenrow">
          {d.kind === "weekly" && <div className="xdow" role="radiogroup" aria-label="Day">{[1, 2, 3, 4, 5, 6, 0].map((n) => <button key={n} type="button" role="radio" aria-checked={d.dow === n} className={d.dow === n ? "on" : ""} onClick={() => set({ dow: n })} aria-label={DAYS[n]}>{DAYS[n].slice(0, 1)}</button>)}</div>}
          {timed && <label className="xtime"><Icon n="clock" size={16} /><input type="time" aria-label="Time" value={d.time} onChange={(e) => set({ time: e.target.value })} /></label>}
          {d.kind === "once" && <label className="xtime"><Icon n="cal" size={16} /><input type="datetime-local" aria-label="Date and time" value={d.at} onChange={(e) => set({ at: e.target.value })} /></label>}
        </div>
      )}
      <details className="xdisc"><summary><Icon n="sliders" />More<Icon n="down" size={18} /></summary>
        <div>
          <input aria-label="Name" value={d.title} onChange={(e) => set({ title: e.target.value })} placeholder="Name (taken from what it should do)" />
          <Tiles label="Where the result goes" value={d.deliver} onChange={(v) => set({ deliver: v })} options={[{ value: "main", icon: "chat", title: "In chat" }, { value: "inbox", icon: "bell", title: "As a notification" }]} />
          <Tiles label="How much work each run may do" value={effortOf(d)} onChange={(v) => { const e = EFFORT.find((x) => x.value === v)!; set({ max_iterations: e.steps, token_budget: e.tokens }); }} options={EFFORT.map((e) => ({ value: e.value, title: e.title, dots: e.dots }))} />
        </div></details>
      {err && <div className="banner" role="alert">{err}</div>}
      <button className="btn primary wide" disabled={!ready(d) || busy} onClick={save}>{busy ? <Icon n="spin" /> : <Icon n="check" size={16} />}{task ? "Save" : "Schedule"}</button>
    </Sheet>
  );
}

/** One task: history first (that is what you open it for), then the few actions. */
export function TaskDetail({ task, runs, onClose, onEdit, onChange }: { task: S["TaskOut"] | null; runs: S["TaskRunOut"][]; onClose: () => void; onEdit: () => void; onChange: () => void }) {
  const [sure, setSure] = useState(false), [err, setErr] = useState<string | null>(null), [busy, setBusy] = useState(false);
  useEffect(() => { setSure(false); setErr(null); }, [task?.id]);
  const run = async (f: () => Promise<unknown>, close = false) => { setBusy(true); setErr(null); try { await f(); onChange(); if (close) onClose(); } catch (e) { setErr(msgOf(e)); } setBusy(false); };
  const t = task;
  const ordered = [...runs].sort((a, b) => a.started_at.localeCompare(b.started_at));
  return (
    <Sheet open={!!t} onOpenChange={(o) => !o && onClose()} title={t?.title ?? "Task"}>
      {t && <>
        <div className="xsheet-h"><h3>{t.title}</h3></div>
        <p className="xhint" style={{ padding: 0 }}>{human(t)}{t.next_run_at && t.enabled ? ` · next ${ago(t.next_run_at)}` : ""}{!t.enabled ? " · paused" : ""}</p>
        <Group>
          <Row icon="play" title="Run now" onClick={() => run(() => api.post("/api/tasks/{tid}/run", { path: { tid: t.id } }))} chev />
          <Row icon="edit" title="Edit" onClick={onEdit} chev />
        </Group>
        <div className="xsec"><header><h2>History</h2><RunStrip runs={ordered.slice(-12).map(dotOf)} empty="" /></header>
          {runs.length === 0 ? <div className="xempty" style={{ padding: 18 }}><span>It hasn&apos;t run yet.</span></div> : (
            <div className="xcardbox" style={{ padding: "4px 16px" }}>{[...ordered].reverse().slice(0, 10).map((r) => (
              <div key={r.id} className="xrun"><div className="row between"><span className="row"><i className={"xdot " + (dotOf(r) === "skip" ? "" : dotOf(r))} />{ago(r.started_at)}</span>{r.conversation_id && <Link href={`/c/${r.conversation_id}`} className="xs">See how it worked</Link>}</div>
                {(r.error ?? r.output) && <div className="xout">{(r.error ?? r.output).slice(0, 600)}</div>}</div>))}</div>)}
        </div>
        {t.webhook_path && <details className="xdisc"><summary><Icon n="zap" />Webhook<Icon n="down" size={18} /></summary><div><code className="inline" style={{ wordBreak: "break-all" }}>POST {t.webhook_path}</code></div></details>}
        {err && <div className="banner" role="alert">{err}</div>}
        {sure ? <div className="xbtns"><button className="btn wide" onClick={() => setSure(false)}>Keep it</button><button className="btn wide danger" disabled={busy} onClick={() => run(() => api.delete("/api/tasks/{tid}", { path: { tid: t.id } }), true)}>Delete task</button></div>
          : <button className="btn danger wide" onClick={() => setSure(true)}><Icon n="trash" size={16} />Delete</button>}
      </>}
    </Sheet>
  );
}
