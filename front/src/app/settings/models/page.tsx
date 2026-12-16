"use client";
import { useState } from "react";
import Icon from "@/components/Icons";
import { Group, Row, Section } from "@/components/ui/List";
import Switch from "@/components/ui/Switch";
import { api, S } from "@/lib/api";
import { Err, msgOf, useGet } from "@/lib/ui";
import { SetHead } from "../parts";
import { AddProvider, ModelSheet } from "./parts";

const ROLES: [keyof S["RolesConfig"], string][] = [["reasoning", "Hard problems"], ["extraction", "Remembering things"], ["summarization", "Summaries"], ["embedding", "Search by meaning"]];

export default function Models() {
  const prov = useGet("/api/providers"), models = useGet("/api/models"), presets = useGet("/api/presets"), roles = useGet("/api/config/roles"), routing = useGet("/api/config/routing");
  const [adding, setAdding] = useState(false), [open, setOpen] = useState<S["ModelOut"] | null>(null), [err, setErr] = useState<string | null>(null);
  const [rmProv, setRmProv] = useState<S["ProviderOut"] | null>(null);
  const reload = () => { prov.reload(); models.reload(); roles.reload(); };
  const run = async (f: () => Promise<unknown>) => { try { setErr(null); await f(); } catch (e) { setErr(msgOf(e)); } };
  const defaultId = roles.data?.chat ?? models.data?.[0]?.id;
  const nameOf = (id: string) => prov.data?.find((p) => p.id === id)?.name ?? "";
  return (
    <>
      <SetHead title="Models" right={<button className="btn primary" onClick={() => setAdding(true)}><Icon n="plus" size={16} />Add</button>} />
      <Err msg={err} />
      {models.data && models.data.length === 0 && (
        <div className="xempty"><Icon n="cpu" size={28} /><span className="xt">No models yet</span><span>Add a provider with your own key, then pick its models.</span><button className="btn primary" onClick={() => setAdding(true)}>Add a provider</button></div>
      )}
      {models.data && models.data.length > 0 && (
        <Section title="Models">
          <Group>{models.data.map((m) => <Row key={m.id} mono={m.label} title={m.label} sub={`${nameOf(m.provider_id)}${m.id === defaultId ? " · Default" : ""}`} onClick={() => setOpen(m)} dot={m.id === defaultId ? "ok" : undefined} chev />)}</Group>
        </Section>
      )}
      {prov.data && prov.data.length > 0 && (
        <Section title="Providers">
          <Group>{prov.data.map((p) => <Row key={p.id} mono={p.name} title={p.name} sub={`Key ${p.key_hint || "not set"}`} right={
            rmProv?.id === p.id ? <span className="xbtns"><button className="btn sm" onClick={() => setRmProv(null)}>Keep</button><button className="btn sm danger" onClick={() => run(async () => { await api.delete("/api/providers/{pid}", { path: { pid: p.id } }); setRmProv(null); reload(); })}>Remove</button></span>
              : <button className="iconbtn" aria-label={`Remove ${p.name}`} onClick={() => setRmProv(p)}><Icon n="trash" size={18} /></button>} />)}</Group>
          {rmProv && <p className="xhint">Removing {rmProv.name} also removes its models.</p>}
        </Section>
      )}
      {models.data && models.data.length > 1 && (
        <details className="xdisc"><summary><Icon n="sliders" />Different models for different jobs<Icon n="down" size={18} /></summary>
          <div>
            {ROLES.map(([k, label]) => (
              <label key={k} className="xfield"><span>{label}</span>
                <select value={roles.data?.[k] ?? ""} onChange={(e) => run(async () => { await api.put("/api/config/roles", { json: { ...roles.data, [k]: e.target.value || null } }); roles.reload(); })}>
                  <option value="">{k === "embedding" ? "Off (search by words only)" : "Same as default"}</option>{models.data!.map((m) => <option key={m.id} value={m.id}>{m.label}</option>)}</select></label>
            ))}
            <Group><Row icon="gauge" title="Pick the model by task" sub="Light, default or complex per message" right={<Switch label="Automatic routing" checked={!!routing.data?.auto} onChange={(v) => run(async () => { await api.put("/api/config/routing", { json: { auto: v } }); routing.reload(); })} />} /></Group>
          </div></details>
      )}
      <AddProvider open={adding} onOpenChange={setAdding} presets={presets.data ?? []} onDone={reload} />
      <ModelSheet m={open} providerName={open ? nameOf(open.provider_id) : ""} isDefault={open?.id === defaultId} onClose={() => setOpen(null)} onChange={reload} />
    </>
  );
}
