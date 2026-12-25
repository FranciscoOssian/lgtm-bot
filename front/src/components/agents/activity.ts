import type { LiveAgent } from "@/lib/agents";
import { kindOf, target } from "@/components/steps";

export const HIGHLIGHT_MS = 3200;
export type Activity = { key: string; icon: string; text: string; tone: "muted" | "signal" | "ok" | "err" };

/** A tool call said in a few words; connected-app tools drop their long prefixes. */
export function toolLabel(name: string, args: Record<string, unknown>): { icon: string; text: string } {
  const call = { id: "", name, args };
  const k = kindOf(call), t = target(call);
  if (name.startsWith("mcp__")) {
    const [, server = "", tool = ""] = name.split("__");
    return { icon: "plug", text: `${tool.replace(new RegExp(`^${server}[-_]`), "").replace(/[-_]/g, " ")} ${t}`.trim().replace(/^./, (c) => c.toUpperCase()) };
  }
  return { icon: k.icon, text: `${k.verb} ${t}`.trim() };
}

/** What an agent is doing right now, in one line: the drawer and the panel read the same. */
export function activityOf(a: LiveAgent, now: number): Activity {
  if (a.status === "done") return { key: "done", icon: "check", text: "Done", tone: "ok" };
  if (a.status === "failed") return { key: "failed", icon: "alert", text: "Failed", tone: "err" };
  if (a.status === "cancelled") return { key: "stopped", icon: "stop", text: "Stopped", tone: "muted" };
  if (a.needs_you) return { key: "need", icon: "shield", text: "Needs you", tone: "signal" };
  if (now - a.toldNow < HIGHLIGHT_MS) return { key: "told" + a.told_at, icon: "send", text: "New goal", tone: "signal" };
  if (a.idle) return { key: "idle", icon: "timer", text: "Waiting for its agents", tone: "muted" };
  if (!a.tool) return { key: "think", icon: "sparkle", text: "Thinking", tone: "muted" };
  const l = toolLabel(a.tool.name, a.tool.args ?? {});
  return { key: l.icon + l.text, ...l, tone: "muted" };
}

export const clock = (ms: number) => { const s = Math.max(0, Math.floor(ms / 1000)); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; };
export const fmtTokens = (n: number) => (n < 1000 ? String(Math.round(n)) : `${(n / 1000).toFixed(1)}k`);
