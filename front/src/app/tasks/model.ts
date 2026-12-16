import type { S } from "@/lib/api";
export type Kind = "daily" | "weekdays" | "weekly" | "once" | "manual" | "custom";
export type Draft = { prompt: string; title: string; kind: Kind; time: string; dow: number; at: string; cron: string; deliver: "main" | "inbox"; max_iterations: number; token_budget: number };
export const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
export const blank = (): Draft => ({ prompt: "", title: "", kind: "daily", time: "09:00", dow: 1, at: "", cron: "", deliver: "main", max_iterations: 15, token_budget: 150000 });

export const TEMPLATES: { icon: string; title: string; prompt: string; kind: Kind; time: string; dow?: number }[] = [
  { icon: "sunrise", title: "Morning brief", prompt: "Look at my calendar and open tasks for today and write a short plan. Flag conflicts and anything that needs a decision from me.", kind: "weekdays", time: "08:30" },
  { icon: "news", title: "Weekly review", prompt: "Review what we worked on this week: what got done, what is stuck, and what I should do first next week.", kind: "weekly", time: "17:00", dow: 5 },
  { icon: "mail", title: "Inbox triage", prompt: "Go through my unread email and list only what needs a reply, with a one-line suggested answer for each.", kind: "daily", time: "12:00" },
  { icon: "idea", title: "Learning nudge", prompt: "Pick one thing I said I wanted to learn and give me a 10-minute exercise for it today.", kind: "daily", time: "19:00" },
];

const hhmm = (h: string | number, m: string | number) => `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}`;
/** Only the cron shapes this screen writes are understood; anything else is kept as "custom" and left untouched. */
export function toDraft(t: S["TaskOut"]): Draft {
  const d = { ...blank(), prompt: t.prompt, title: t.title, deliver: t.deliver, max_iterations: t.max_iterations, token_budget: t.token_budget };
  if (t.trigger_type === "manual") return { ...d, kind: "manual" };
  if (t.trigger_type === "once") return { ...d, kind: "once", at: t.run_at ? new Date(t.run_at).toISOString().slice(0, 16) : "" };
  const m = t.cron?.match(/^(\d{1,2}) (\d{1,2}) \* \* (\*|1-5|[0-6])$/);
  if (t.trigger_type === "cron" && m) return { ...d, kind: m[3] === "*" ? "daily" : m[3] === "1-5" ? "weekdays" : "weekly", time: hhmm(m[2], m[1]), dow: m[3] === "*" || m[3] === "1-5" ? 1 : +m[3] };
  return { ...d, kind: "custom", cron: t.cron ?? "" };
}
export function toInput(d: Draft, timezone: string, enabled = true): S["TaskIn"] {
  const base = { title: (d.title || d.prompt).trim().slice(0, 60), prompt: d.prompt.trim(), deliver: d.deliver, timezone, max_iterations: d.max_iterations, token_budget: d.token_budget, enabled } as S["TaskIn"];
  const [h, m] = d.time.split(":").map(Number);
  if (d.kind === "manual") return { ...base, trigger_type: "manual" };
  if (d.kind === "once") return { ...base, trigger_type: "once", run_at: new Date(d.at).toISOString() };
  if (d.kind === "custom") return { ...base, trigger_type: "cron", cron: d.cron };
  return { ...base, trigger_type: "cron", cron: `${m} ${h} * * ${d.kind === "daily" ? "*" : d.kind === "weekdays" ? "1-5" : d.dow}` };
}
export const ready = (d: Draft) => !!d.prompt.trim() && (d.kind !== "once" || !!d.at) && (d.kind !== "custom" || !!d.cron.trim());

export function human(t: S["TaskOut"]): string {
  const d = toDraft(t);
  const tm = d.time;
  switch (d.kind) {
    case "daily": return `Every day · ${tm}`;
    case "weekdays": return `Weekdays · ${tm}`;
    case "weekly": return `${DAYS[d.dow]} · ${tm}`;
    case "once": return "Once";
    case "manual": return "When you ask";
    default: return t.trigger_type === "event" ? "When a webhook is called" : t.interval_seconds ? `Every ${Math.round(t.interval_seconds / 60)} min` : "Custom schedule";
  }
}
export const kindIcon = (t: S["TaskOut"]) => ({ cron: "repeat", once: "calclock", manual: "hand", interval: "repeat", event: "zap", condition: "zap" }[t.trigger_type] ?? "clock");
