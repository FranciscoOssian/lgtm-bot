// App-level helpers. API access lives in src/lib/api/ (typed from OpenAPI).
export { api, ApiError, runStreamUrl, fileDownloadUrl, workspaces } from "./api/client";
export type { S, Workspace } from "./api/client";

export const fmtCost = (c?: number) => (c ? (c < 0.01 ? `$${c.toFixed(5)}` : `$${c.toFixed(3)}`) : "$0");
export const ago = (iso?: string | null) => {
  if (!iso) return "—";
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (s < 0) return "in " + (s > -3600 ? Math.max(1, Math.round(-s / 60)) + "m" : s > -86400 ? Math.round(-s / 3600) + "h" : Math.round(-s / 86400) + "d");
  return s < 60 ? "now" : s < 3600 ? Math.round(s / 60) + "m ago" : s < 86400 ? Math.round(s / 3600) + "h ago" : Math.round(s / 86400) + "d ago";
};
export const tz = () => { try { return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC"; } catch { return "UTC"; } };

export const RULE_CATS: { key: keyof import("./api/client").S["RulesConfig"]; label: string; hint: string }[] = [
  { key: "files_read", label: "Read files", hint: "Look at files in its workspace" },
  { key: "files_write", label: "Create and edit files", hint: "Write documents, notes and code in its workspace" },
  { key: "commands", label: "Run commands", hint: "Shell commands on its computer" },
  { key: "web", label: "Open web pages", hint: "Read pages from the internet" },
  { key: "connectors_read", label: "Read from your apps", hint: "Calendar, email, docs (read-only tools)" },
  { key: "connectors_write", label: "Act in your apps", hint: "Send, create, change or delete in connected apps" },
  { key: "schedule", label: "Schedule its own work", hint: "Create recurring tasks" },
];
