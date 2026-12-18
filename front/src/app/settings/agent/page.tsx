"use client";
import { useEffect, useState } from "react";
import { Group, Row } from "@/components/ui/List";
import Switch from "@/components/ui/Switch";
import { api } from "@/lib/api";
import { Err, msgOf, useGet } from "@/lib/ui";
import { SetHead } from "../parts";
import PushNotifications from "./notifications";

export default function AgentSettings() {
  const agent = useGet("/api/config/agent");
  const [name, setName] = useState(""), [err, setErr] = useState<string | null>(null), [dark, setDark] = useState(false);
  useEffect(() => { if (agent.data) setName(agent.data.name ?? ""); }, [agent.data]);
  useEffect(() => { setDark(document.documentElement.dataset.theme === "dark"); }, []);
  const put = async (patch: Partial<{ name: string; paused: boolean }>) => {
    try { setErr(null); await api.put("/api/config/agent", { json: { name: name === "Agent" ? "" : name, paused: agent.data?.paused ?? false, ...patch } }); agent.reload(); window.dispatchEvent(new Event("convs-changed")); } catch (e) { setErr(msgOf(e)); }
  };
  const theme = (d: boolean) => { setDark(d); document.documentElement.dataset.theme = d ? "dark" : "light"; try { localStorage.setItem("theme", d ? "dark" : "light"); } catch { /* private mode */ } };
  return (
    <>
      <SetHead title="Agent" />
      <Err msg={err} />
      <div className="xgroup"><div className="xform"><label className="xfield"><span>Name</span><input value={name} maxLength={40} placeholder="Agent" onChange={(e) => setName(e.target.value)} onBlur={() => name !== (agent.data?.name ?? "") && put({ name })} /></label></div></div>
      <Group>
        <Row icon="pause" title="Pause the agent" sub={agent.data?.paused ? "Nothing runs in the background" : "Scheduled and background work is running"} right={<Switch checked={!!agent.data?.paused} onChange={(v) => put({ paused: v })} label="Pause the agent" />} />
        <Row icon="moon" title="Dark mode" right={<Switch checked={dark} onChange={theme} label="Dark mode" />} />
      </Group>
      <PushNotifications />
    </>
  );
}
