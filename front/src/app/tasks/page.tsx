"use client";
import { useCallback, useEffect, useMemo, useState } from "react";
import Icon from "@/components/Icons";
import { Group, Row } from "@/components/ui/List";
import Switch from "@/components/ui/Switch";
import { RunStrip } from "@/components/ui/Trail";
import { api, S } from "@/lib/api";
import { Err, msgOf, useGet } from "@/lib/ui";
import { Draft, human, kindIcon } from "./model";
import TaskComposer from "./TaskChat";
import { useFresh } from "@/lib/hooks/useFresh";
import { dotOf, TaskDetail, TaskForm } from "./TaskSheets";

const when = (iso: string) => { const d = new Date(iso), t = d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }), n = new Date(); const tom = new Date(n.getTime() + 864e5);
  return d.toDateString() === n.toDateString() ? `Today ${t}` : d.toDateString() === tom.toDateString() ? `Tomorrow ${t}` : d.toLocaleDateString([], { weekday: "short", day: "numeric", month: "short" }) + " " + t; };

export default function Tasks() {
  const { data, error, reload } = useGet("/api/tasks", undefined, 10000);
  const [runs, setRuns] = useState<Record<string, S["TaskRunOut"][]>>({});
  const [form, setForm] = useState<{ open: boolean; task: S["TaskOut"] | null; seed?: Partial<Draft> }>({ open: false, task: null });
  const [openId, setOpenId] = useState<string | null>(null), [err, setErr] = useState<string | null>(null);

  const loadRuns = useCallback(async (list: S["TaskOut"][]) => {
    const out: Record<string, S["TaskRunOut"][]> = {};
    await Promise.all(list.slice(0, 30).map(async (t) => { out[t.id] = await api.get("/api/tasks/{tid}/runs", { path: { tid: t.id } }).catch(() => []); }));
    setRuns(out);
  }, []);
  const sig = (data ?? []).map((t) => t.id + t.last_run_at + t.status).join();
  useEffect(() => { if (data) loadRuns(data); }, [sig]); // eslint-disable-line react-hooks/exhaustive-deps

  const toggle = async (t: S["TaskOut"], on: boolean) => {
    try { setErr(null); await api.put("/api/tasks/{tid}", { path: { tid: t.id }, json: { title: t.title, prompt: t.prompt, trigger_type: t.trigger_type, cron: t.cron, run_at: t.run_at, interval_seconds: t.interval_seconds, timezone: t.timezone, deliver: t.deliver, max_iterations: t.max_iterations, token_budget: t.token_budget, model_config_id: t.model_config_id, enabled: on } as S["TaskIn"] }); reload(); } catch (e) { setErr(msgOf(e)); }
  };
  const sorted = useMemo(() => [...(data ?? [])].sort((a, b) => (+b.enabled - +a.enabled) || (a.next_run_at ?? "9").localeCompare(b.next_run_at ?? "9")), [data]);
  const open = data?.find((t) => t.id === openId) ?? null;
  const fresh = useFresh(data?.map((t) => t.id));
  const strip = (t: S["TaskOut"]) => (runs[t.id] ?? []).slice().sort((a, b) => a.started_at.localeCompare(b.started_at)).slice(-7).map(dotOf);

  return (
    <div className="xpage">
      <div className="xhead"><h1>Tasks</h1><button className="btn" onClick={() => setForm({ open: true, task: null, seed: undefined })} aria-label="Create with a form"><Icon n="sliders" size={16} />Form</button></div>
      <TaskComposer onChanged={reload} />
      <Err msg={err ?? error} />
      {data && data.length === 0 && <div className="xempty"><Icon n="clock" size={30} /><span className="xt">No tasks yet</span><span>Say or type one above. It keeps running when this tab is closed.</span></div>}
      {sorted.length > 0 && (
        <Group label="Tasks">{sorted.map((t) => (
          <Row key={t.id} className={fresh.has(t.id) ? "fresh" : undefined} icon={kindIcon(t)} tone={t.status === "failed" ? "err" : undefined} title={t.title}
            sub={t.enabled ? (t.next_run_at ? when(t.next_run_at) : human(t)) : "Paused"} sub2={t.enabled && t.next_run_at ? human(t) : undefined}
            right={<span className="row" style={{ gap: 12 }}><RunStrip runs={strip(t)} empty="" /><span onClick={(e) => e.stopPropagation()}><Switch checked={t.enabled} onChange={(v) => toggle(t, v)} label={`${t.title} on or off`} /></span></span>}
            onClick={() => setOpenId(t.id)} />
        ))}</Group>
      )}
      <TaskForm open={form.open} task={form.task} seed={form.seed} onClose={() => setForm({ open: false, task: null })} onSaved={reload} />
      <TaskDetail task={open} runs={open ? runs[open.id] ?? [] : []} onClose={() => setOpenId(null)} onEdit={() => { setForm({ open: true, task: open }); setOpenId(null); }} onChange={reload} />
    </div>
  );
}
