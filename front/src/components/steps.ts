import type { ToolCall } from "@/lib/types";

/** What a tool step IS, said with an icon first and a few words only where the icon is not enough. */
export const KIND: Record<string, { icon: string; verb: string }> = {
  read_file: { icon: "file", verb: "Read" }, write_file: { icon: "edit", verb: "Write" }, edit_file: { icon: "edit", verb: "Edit" }, list_dir: { icon: "folder", verb: "Look in" },
  grep: { icon: "search", verb: "Search files for" }, bash: { icon: "term", verb: "Run" }, web_search: { icon: "search", verb: "Search the web for" }, web_fetch: { icon: "globe", verb: "Open" }, todo_write: { icon: "list", verb: "Plan" },
  search_memory: { icon: "brain", verb: "Recall" }, save_memory: { icon: "brain", verb: "Remember" }, update_memory: { icon: "brain", verb: "Update memory" }, invalidate_memory: { icon: "brain", verb: "Forget" },
  search_conversations: { icon: "history", verb: "Search past chats for" }, notify_user: { icon: "bell", verb: "Notify you" }, schedule_task: { icon: "calclock", verb: "Schedule" },
  list_tasks: { icon: "calclock", verb: "Check your tasks" }, update_task: { icon: "calclock", verb: "Change task" }, delete_task: { icon: "calclock", verb: "Delete task" },
  compact_context: { icon: "history", verb: "Compact context" }, follow_up: { icon: "timer", verb: "Come back to this" }, mcp_search_tools: { icon: "search", verb: "Find tools for" }, mcp_load_tools: { icon: "plug", verb: "Activate tools" },
  spawn_agent: { icon: "bot", verb: "Start agent" }, send_message: { icon: "send", verb: "Message" }, list_agents: { icon: "bot", verb: "Check agents" }, stop_agent: { icon: "stop", verb: "Stop agent" }, suggest_connector: { icon: "plug", verb: "Suggest connecting" }, ask_user: { icon: "msg", verb: "Ask you" },
};
export const kindOf = (c: ToolCall) => KIND[c.name] ?? (c.name.startsWith("mcp__") ? { icon: "plug", verb: c.name.replace(/^mcp__/, "").replace("__", " · ") } : { icon: "tool", verb: c.name.replaceAll("_", " ") });

export function target(c: ToolCall): string {
  const a = (c.args ?? {}) as Record<string, unknown>;
  if (c.name === "send_message") return String(a.text ?? "").slice(0, 80);
  if (c.name === "stop_agent") return "";
  if (a.path === "." || a.path === "" || a.path === "./") return a.recursive ? "the workspace (all folders)" : "the workspace";
  const v = a.command ?? a.path ?? a.url ?? a.query ?? a.title ?? a.note ?? a.server ?? (Array.isArray(a.tools) && a.tools.length ? a.tools.join(", ") : undefined) ?? (typeof a.text === "string" ? a.text.slice(0, 80) : undefined) ?? (Array.isArray(a.todos) ? `${a.todos.length} items` : "");
  return String(v ?? "");
}
export const stateOf = (c: ToolCall) => (c.awaiting ? "wait" : c.result == null ? "run" : c.is_error ? "err" : "ok");

/** Shell commands are approved one at a time: "always allow" would unlock every later command in the chat. */
export const canRemember = (c: ToolCall) => c.access !== "exec";
