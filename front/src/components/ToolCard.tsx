"use client";
import Spinner from "@/components/ui/Spinner";
import { useState } from "react";
import type { ToolCall } from "@/lib/types";
import { AnimatePresence, motion } from "motion/react";
import Icon from "./Icons";

// Neutral names (no tense): the same label must read right while waiting, running, done or failed.
const LABEL: Record<string, string> = { read_file: "Read file", write_file: "Write file", edit_file: "Edit file", list_dir: "List folder", grep: "Search files", bash: "Run command", web_fetch: "Open page",
  todo_write: "Update plan", search_memory: "Search memory", save_memory: "Save to memory", update_memory: "Update memory", invalidate_memory: "Forget", search_conversations: "Search past chats",
  notify_user: "Notify you", schedule_task: "Schedule a task", follow_up: "Set a follow-up", mcp_search_tools: "Find tools", mcp_load_tools: "Activate tools", ask_user: "Ask you" };

function summary(c: ToolCall): string {
  const a = (c.args ?? {}) as Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any -- tool args are free-form JSON
  if (a.path === "." || a.path === "" || a.path === "./") return "workspace";
  return String(a.command ?? a.path ?? a.url ?? a.query ?? a.title ?? a.note ?? a.server ?? (Array.isArray(a.tools) && a.tools.length ? a.tools.join(", ") : undefined) ?? a.text?.slice?.(0, 80) ?? (a.todos ? `${a.todos.length} items` : ""));
}
const state = (c: ToolCall) => (c.awaiting ? "wait" : c.result == null ? "run" : c.is_error ? "err" : "ok");

export function ToolRow({ call, onApprove }: { call: ToolCall; onApprove: (id: string, d: "allow" | "allow_session" | "deny") => void }) {
  const [open, setOpen] = useState(false);
  const s = state(call);
  const label = call.name.startsWith("mcp__") ? call.name.replace(/^mcp__/, "").replace("__", " · ") : LABEL[call.name] ?? call.name;
  return (
    <div className={"tool " + s}>
      <button className="toolhead" onClick={() => setOpen(!open)} aria-expanded={open}>
        <b>{label}</b><span className="clip muted">{summary(call)}</span>
        <span className={"pill " + s}>{s === "run" && <Spinner size={12} />}{{ wait: "Needs you", run: "Working", err: "Failed", ok: "Done" }[s]}</span>
      </button>
      {call.awaiting && (
        <div className="approve">
          <div className="why">Your rules ask for approval before this:</div>
          <pre>{call.name === "bash" ? String((call.args as { command?: string }).command ?? "") : JSON.stringify(call.args, null, 2)}</pre>
          <div className="row wrap">
            <button className="btn primary sm" onClick={() => onApprove(call.id, "allow")}>Approve</button>
            {call.access !== "exec" && <button className="btn sm" onClick={() => onApprove(call.id, "allow_session")}>Approve all like this (this chat)</button>}
            <button className="btn danger sm" onClick={() => onApprove(call.id, "deny")}>Decline</button>
          </div>
        </div>
      )}
      {open && (
        <div className="toolbody">
          <div className="muted small">Details</div><pre>{JSON.stringify(call.args, null, 2)}</pre>
          {call.result != null && <><div className="muted small">Result{call.duration_ms ? ` · ${call.duration_ms}ms` : ""}</div><pre className={call.is_error ? "errtext" : ""}>{call.result}</pre></>}
        </div>
      )}
    </div>
  );
}

/** One collapsible "Worked · N steps" block per assistant turn; opens by itself while something needs the user. */
export default function ToolGroup({ calls, onApprove, live }: { calls: ToolCall[]; onApprove: (id: string, d: "allow" | "allow_session" | "deny") => void; live: boolean }) {
  const [open, setOpen] = useState(false);
  const waiting = calls.some((c) => c.awaiting);
  const running = live && calls.some((c) => c.result == null && !c.awaiting);
  const shown = open || waiting;
  const failed = calls.filter((c) => c.is_error).length;
  return (
    <div className={"group" + (shown ? " open" : "")}>
      <button className="grouphead" onClick={() => setOpen(!open)} aria-expanded={shown}>
        <motion.span className="caret" animate={{ rotate: shown ? 90 : 0 }} style={{ display: "inline-flex" }}><Icon n="chev" size={14} /></motion.span>
        {running ? <><Spinner size={12} />Working… {calls.length} step{calls.length > 1 ? "s" : ""}</> : <>Worked · {calls.length} step{calls.length > 1 ? "s" : ""}{failed ? ` · ${failed} failed` : ""}</>}
      </button>
      <AnimatePresence initial={false}>
        {shown && <motion.div key="rows" initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }} transition={{ duration: 0.22, ease: [0.16, 1, 0.3, 1] }} style={{ overflow: "hidden" }}>
          {calls.map((c) => <ToolRow key={c.id} call={c} onApprove={onApprove} />)}
        </motion.div>}
      </AnimatePresence>
    </div>
  );
}
