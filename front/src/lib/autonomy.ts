import type { S } from "./api";
export type Rules = S["RulesConfig"];
export type RuleKey = keyof Rules;
export type RuleVal = Rules[RuleKey];

export const CATS: { key: RuleKey; label: string; icon: string }[] = [
  { key: "files_read", label: "Read files", icon: "file" },
  { key: "files_write", label: "Create and edit files", icon: "edit" },
  { key: "web", label: "Open web pages", icon: "globe" },
  { key: "connectors_read", label: "Read from your apps", icon: "plug" },
  { key: "connectors_write", label: "Act in your apps", icon: "zap" },
  { key: "schedule", label: "Schedule its own work", icon: "clock" },
  { key: "commands", label: "Run commands", icon: "term" },
];

/** Presets are shortcuts for the seven switches, nothing more. Commands stay on "Ask me" in every preset: the shell tool is not sandboxed. */
export const PRESETS: { id: string; title: string; note: string; icon: string; rules: Rules }[] = [
  { id: "careful", title: "Careful", icon: "hand", note: "Reads freely. Asks before anything else.", rules: { files_read: "allow", files_write: "ask", web: "ask", connectors_read: "ask", connectors_write: "ask", schedule: "ask", commands: "ask" } },
  { id: "balanced", title: "Balanced", icon: "shield", note: "Reads and browses on its own. Asks before changing things.", rules: { files_read: "allow", files_write: "allow", web: "allow", connectors_read: "allow", connectors_write: "ask", schedule: "ask", commands: "ask" } },
  { id: "trusting", title: "Trusting", icon: "zap", note: "Acts on its own. Asks only for commands.", rules: { files_read: "allow", files_write: "allow", web: "allow", connectors_read: "allow", connectors_write: "allow", schedule: "allow", commands: "ask" } },
];
export const presetOf = (r?: Rules | null) => (r ? PRESETS.find((p) => CATS.every((c) => p.rules[c.key] === r[c.key]))?.id ?? null : null);
