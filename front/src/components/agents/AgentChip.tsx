"use client";
import { useEffect } from "react";
import { useAgents } from "@/lib/agents";
import AgentDots, { agentShape } from "@/components/ui/AgentDots";
import type { ToolCall } from "@/lib/types";

const ID = /^[0-9a-f]{32}$/;
/** The agent a step is about: the one it started, messaged or stopped. */
export function agentIdOf(c?: ToolCall): string | null {
  if (!c || c.is_error) return null;
  const a = (c.args ?? {}) as Record<string, unknown>;
  const v = c.name === "spawn_agent" ? c.result : c.name === "send_message" ? a.to : c.name === "stop_agent" ? a.agent_id : null;
  return typeof v === "string" && ID.test(v.trim()) ? v.trim() : null;
}

/** That agent's face in the work line: moving while it works, asleep once it is over. */
export default function AgentChip({ id, size = 22 }: { id: string; size?: number }) {
  const { known, learn } = useAgents();
  const a = known[id];
  useEffect(() => { if (!a) { const t = setTimeout(() => learn(id), 2000); return () => clearTimeout(t); } }, [a, id, learn]);
  if (!a) return <span style={{ width: size, height: size, borderRadius: "50%", background: "var(--panel2)", display: "block" }} />; // face not loaded yet: keep its place visible
  return <AgentDots shape={agentShape(a.shape)} size={size} state={a.status === "running" ? "working" : "paused"} />;
}
