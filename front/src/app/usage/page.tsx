"use client";
import { useState } from "react";
import { ago, fmtCost } from "@/lib/api";
import { Err, Page, useGet } from "@/lib/ui";

const n = (x: number) => x.toLocaleString();

export default function Usage() {
  const [days, setDays] = useState(7);
  const { data, error } = useGet("/api/usage/summary", { query: { days } }, 10000);
  const tot = data?.by_model.reduce((a, r) => ({ calls: a.calls + r.calls, tokens: a.tokens + r.input + r.output, cached: a.cached + r.cached, cost: a.cost + r.cost }), { calls: 0, tokens: 0, cached: 0, cost: 0 });
  const max = Math.max(1, ...(data?.by_day.map((d) => d.tokens) ?? [1]));
  return (
    <Page title="Usage" sub="Tokens and estimated cost per execution. Cost uses the prices you set per model; providers report usage differently." actions={
      <select className="sel" aria-label="Period" value={days} onChange={(e) => setDays(+e.target.value)}><option value={1}>24h</option><option value={7}>7 days</option><option value={30}>30 days</option></select>}>
      <Err msg={error} />
      {tot && <div className="stats"><div><span>Model calls</span><b>{n(tot.calls)}</b></div><div><span>Tokens</span><b>{n(tot.tokens)}</b></div><div><span>Cached input</span><b>{n(tot.cached)}</b></div><div><span>Est. cost</span><b>{fmtCost(tot.cost)}</b></div></div>}
      <div className="card"><h3>Tokens per day</h3><div className="bars">{data?.by_day.map((d) => <div key={d.day} title={`${d.day}: ${n(d.tokens)} tokens, ${fmtCost(d.cost)}`}><i style={{ height: `${Math.max(3, (d.tokens / max) * 100)}%` }} /><span>{d.day.slice(5)}</span></div>)}</div></div>
      <div className="card"><h3>By model</h3><div className="tablewrap"><table><thead><tr><th>Provider / model</th><th>Purpose</th><th>Calls</th><th>In</th><th>Out</th><th>Cached</th><th>Avg ms</th><th>Cost</th></tr></thead>
        <tbody>{data?.by_model.map((r, i) => <tr key={i}><td>{r.provider} / {r.model}</td><td>{r.purpose}</td><td>{n(r.calls)}</td><td>{n(r.input)}</td><td>{n(r.output)}</td><td>{n(r.cached)}</td><td>{r.avg_ms}</td><td>{fmtCost(r.cost)}</td></tr>)}</tbody></table></div></div>
      <div className="card"><h3>Recent calls</h3><div className="tablewrap"><table><tbody>{data?.recent.map((r, i) => <tr key={i}><td>{ago(r.ts)}</td><td>{r.model}</td><td>{r.purpose}</td><td>{n(r.input)} in</td><td>{n(r.output)} out</td><td>{r.duration_ms}ms</td><td>{fmtCost(r.cost)}</td></tr>)}</tbody></table></div></div>
    </Page>
  );
}
