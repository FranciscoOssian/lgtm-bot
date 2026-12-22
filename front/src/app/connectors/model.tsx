import UITile from "@/components/ui/Tile";
import type { S } from "@/lib/api";

export type Entry = S["RegistryEntry"];
export type Launch = { transport: "stdio" | "http"; command: string; args: string[]; url: string; env: string[] };
/** One thing that can be connected: an entry of the registry, or typed by hand. */
export type Cand = {
  key: string; name: string; blurb: string; description?: string; icon?: string; iconUrl?: string | null; category?: string; source: "registry" | "custom";
  entry?: Entry; launch: Launch; slug: string; catalogId?: string;
  /** Provider domain: MCP connections (JSON registry/custom) or a hub like Composio. */
  provider?: "mcp" | "composio"; providerRef?: string; connectionProvider?: string; authKind?: string;
  official?: boolean; publisher?: string;
  /** Why this one can't be connected yet (shown instead of the Connect button). */
  block?: string;
  /** Entries without a fixed URL: the user pastes theirs, which must match this regex. */
  ownUrl?: string;
  /** Entries whose last argument is a path the user must supply. */
  arg?: { label: string; hint?: string; value: string };
};

export const CAT_ICON: Record<string, string> = {
  popular: "star", files: "folder", mail: "mail", messages: "msg", notes: "notes", tasks: "kanban", dev: "code", data: "db", web: "globe", design: "palette",
  docs: "book", research: "flask", sales: "megaphone", finance: "wallet", commerce: "cart", travel: "plane", events: "ticket", health: "health", legal: "law",
  education: "school", media: "music", ai: "bot", other: "layers",
};
const ARG: Record<string, { label: string; hint?: string; value: string }> = {
  filesystem: { label: "Folder", hint: "A path inside the agent's container. Your computer's folders are not visible to it.", value: "/data/workspace" },
};

export const emptyLaunch: Launch = { transport: "stdio", command: "", args: [], url: "", env: [] };

export function slugify(name: string, taken: Set<string>) {
  const base = (name.split("/").pop() ?? name).toLowerCase().replace(/[^a-z0-9-]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 24) || "server";
  let out = base, i = 2;
  while (taken.has(out)) out = `${base}-${i++}`;
  return out;
}

export function blockOf(e: Entry): string | undefined {
  if (e.connect.transport === "sse") return "Uses an older connection type (SSE) this build doesn't support yet.";
  return undefined;
}

export function fromEntry(e: Entry, taken: Set<string>): Cand {
  const c = e.connect, http = c.transport !== "stdio";
  const args = [...(c.args ?? [])];
  const arg = ARG[e.id] && args.length ? { ...ARG[e.id] } : undefined;
  return {
    key: "r:" + e.id, name: e.name, blurb: e.tagline || e.description, description: e.description, iconUrl: e.icon, icon: CAT_ICON[e.category], category: e.category,
    source: "registry", entry: e, official: e.official, publisher: e.publisher.name,
    slug: slugify(e.id, taken), catalogId: e.id, block: blockOf(e), ownUrl: http && !c.url ? c.url_template ?? undefined : undefined, arg,
    provider: "mcp", providerRef: e.id, connectionProvider: "mcp", authKind: c.auth,
    launch: { transport: http ? "http" : "stdio", command: c.command ?? "", args, url: c.url ?? "", env: c.headers ?? [] },
  };
}

/** A provider offering (Composio toolkit, etc.) as a connectable candidate. MCP entries keep using fromEntry. */
export function fromIntegration(item: S["IntegrationItem"], option: S["IntegrationOptionOut"], taken: Set<string>): Cand {
  const provider = option.connection_provider === "composio" ? "composio" : "mcp";
  const category = option.category || item.category || "other";
  const blurb = option.tagline || item.tagline || option.description || item.description || "";
  return {
    key: `i:${option.provider}:${option.provider_ref}`, name: option.name || item.name,
    blurb, description: option.description || item.description || "", iconUrl: option.icon ?? item.icon, icon: CAT_ICON[category] ?? "plug", category,
    source: "registry", launch: { ...emptyLaunch }, slug: slugify(option.provider_ref || item.integration_key, taken),
    catalogId: option.provider === "json" ? option.provider_ref : undefined,
    provider, providerRef: option.provider_ref, connectionProvider: option.connection_provider, authKind: option.auth_kind,
    official: option.official ?? item.official, publisher: option.publisher || item.publisher,
  };
}

/** Real origin of a catalog record (never assume the JSON registry is the official one). */
export const providerLabel = (p?: string) => (p === "composio" ? "Composio" : p === "json" || p === "mcp" ? "JSON Registry" : "");
export const sourceLabel = (c: Cand) => (c.source === "custom" ? "Custom" : providerLabel(c.provider));
export const sourceIcon = (c: Cand) => (c.source === "custom" ? "plug" : c.provider === "composio" ? "cloud" : "layers");
export const serverSourceLabel = (s: { provider?: string | null; catalog_id?: string | null }) =>
  s.provider === "composio" ? "Composio" : s.catalog_id ? "JSON Registry" : "Custom";

export function Tile({ name, icon, src, lg }: { name: string; icon?: string; src?: string | null; lg?: boolean }) {
  return <UITile label={name} icon={icon} src={src} size={lg ? 56 : 40} />;
}

export const parseEnv = (s: string) => Object.fromEntries(s.split("\n").map((l) => l.trim()).filter((l) => l.includes("=")).map((l) => { const i = l.indexOf("="); return [l.slice(0, i).trim(), l.slice(i + 1).trim()]; }));
export const toolsLabel = (n: number) => (n === 1 ? "1 tool" : `${n} tools`);
export const commandLine = (l: Launch) => (l.transport === "http" ? l.url : [l.command, ...l.args].join(" "));
export const host = (u?: string | null) => { try { return u ? new URL(u).hostname.replace(/^www\./, "") : ""; } catch { return ""; } };
