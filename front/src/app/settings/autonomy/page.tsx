"use client";
import { useState } from "react";
import Choice from "@/components/ui/Choice";
import { Group, Row } from "@/components/ui/List";
import Tri, { ruleWords, type Rule } from "@/components/ui/Tri";
import { api } from "@/lib/api";
import { CATS, presetOf, PRESETS, type RuleKey } from "@/lib/autonomy";
import { Err, msgOf, useGet } from "@/lib/ui";
import { SetHead } from "../parts";

export default function Autonomy() {
  const rules = useGet("/api/config/rules");
  const [err, setErr] = useState<string | null>(null);
  const save = async (next: NonNullable<typeof rules.data>) => { try { setErr(null); await api.put("/api/config/rules", { json: next }); rules.reload(); } catch (e) { setErr(msgOf(e)); } };
  const cur = presetOf(rules.data);
  return (
    <>
      <SetHead title="Autonomy" />
      <Err msg={err} />
      <Choice label="How much it does on its own" cols={3} value={cur} onChange={(id) => save(PRESETS.find((p) => p.id === id)!.rules)}
        options={PRESETS.map((p) => ({ value: p.id, icon: p.icon, title: p.title, note: p.note }))} />
      <Group label="Rules">
        {CATS.map((c) => {
          const v = (rules.data?.[c.key] ?? "ask") as Rule;
          return <Row key={c.key} className="wrap" icon={c.icon} tone={c.key === "commands" ? "amber" : undefined} title={c.label}
            sub={ruleWords[v] + (c.key === "commands" ? " · not sandboxed" : "")}
            right={<Tri label={c.label} value={v} onChange={(o) => rules.data && save({ ...rules.data, [c.key as RuleKey]: o })} />} />;
        })}
      </Group>
      <p className="xhint">When it is working on its own and needs an answer, the request waits under the bell.</p>
    </>
  );
}
