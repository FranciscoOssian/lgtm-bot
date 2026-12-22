"use client";
import { useEffect, useState } from "react";
import { Group, Row } from "@/components/ui/List";
import Segmented from "@/components/ui/Segmented";
import Switch from "@/components/ui/Switch";
import { api } from "@/lib/api";
import { useTheme, type ThemePref } from "@/lib/theme";
import { Err, msgOf, useGet } from "@/lib/ui";
import { SetHead } from "../parts";
import PushNotifications from "./notifications";

const THEMES: { value: ThemePref; label: string }[] = [
  { value: "light", label: "Light" },
  { value: "dark", label: "Dark" },
  { value: "system", label: "System" },
];

export default function AgentSettings() {
  const agent = useGet("/api/config/agent");
  const { pref, resolved, setPref } = useTheme();
  const [name, setName] = useState(""), [err, setErr] = useState<string | null>(null);
  useEffect(() => { if (agent.data) setName(agent.data.name ?? ""); }, [agent.data]);
  const put = async (patch: Partial<{ name: string; paused: boolean }>) => {
    try { setErr(null); await api.put("/api/config/agent", { json: { name: name === "Agent" ? "" : name, paused: agent.data?.paused ?? false, ...patch } }); agent.reload(); window.dispatchEvent(new Event("convs-changed")); } catch (e) { setErr(msgOf(e)); }
  };
  return (
    <>
      <SetHead title="Agent" />
      <Err msg={err} />
      <div className="xgroup"><div className="xform"><label className="xfield"><span>Name</span><input value={name} maxLength={40} placeholder="Agent" onChange={(e) => setName(e.target.value)} onBlur={() => name !== (agent.data?.name ?? "") && put({ name })} /></label></div></div>
      <div className="xgroup"><div className="xform">
        <div className="xfield"><span>Theme</span>
          <Segmented label="Theme" fill value={pref} onChange={setPref} options={THEMES} />
          <small>{pref === "system" ? `Follows your device appearance (currently ${resolved}).` : `Always ${pref}.`}</small>
        </div>
      </div></div>
      <Group>
        <Row icon="pause" title="Pause the agent" sub={agent.data?.paused ? "Nothing runs in the background" : "Scheduled and background work is running"} right={<Switch checked={!!agent.data?.paused} onChange={(v) => put({ paused: v })} label="Pause the agent" />} />
      </Group>
      <PushNotifications />
    </>
  );
}
