import UITile from "@/components/ui/Tile";
import type { S } from "@/lib/api";

export type Launch = { transport: "stdio" | "http"; command: string; args: string[]; url: string; env: string[] };
/** One thing that can be connected, whatever its origin (our list, the community registry, or typed by hand). */
export type Cand = {
  key: string; name: string; blurb: string; icon?: string; iconUrl?: string | null; category?: string; source: "catalog" | "registry" | "custom";
  /** What we can honestly say about a community server: who claims to publish it, when it was updated, where it runs. Not verified. */
  meta?: { publisher: string; updated: string | null; hosted: boolean };
  launch: Launch; slug: string; catalogId?: string; repo?: string | null;
  /** Catalog entries whose last argument is a path / URL the user must supply. */
  arg?: { label: string; hint?: string; value: string };
};

export const CAT_ICON: Record<string, string> = { Web: "globe", Dev: "code", Docs: "book", Data: "db", Files: "folder", Notes: "notes", Messages: "msg", "Calendar & mail": "mail", Utilities: "tool", Popular: "star", Community: "layers" };
const ARG: Record<string, { label: string; hint?: string; value: string }> = {
  filesystem: { label: "Folder", hint: "A path inside the agent's container. Your computer's folders are not visible to it.", value: "/data/workspace" },
  sqlite: { label: "Database file", hint: "A path inside the agent's container.", value: "/data/workspace/db.sqlite" },
  postgres: { label: "Connection URL", value: "postgresql://user:pass@host/db" },
};

export const emptyLaunch: Launch = { transport: "stdio", command: "", args: [], url: "", env: [] };

export function slugify(name: string, taken: Set<string>) {
  const base = (name.split("/").pop() ?? name).toLowerCase().replace(/[^a-z0-9-]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 24) || "server";
  let out = base, i = 2;
  while (taken.has(out)) out = `${base}-${i++}`;
  return out;
}

export function fromCatalog(e: S["CatalogEntry"]): Cand {
  const args = [...(e.args ?? [])];
  const special = ARG[e.id];
  const arg = special && args.length ? { ...special, value: special.value } : undefined;
  return { key: "c:" + e.id, name: e.name, blurb: e.description, icon: CAT_ICON[e.category], category: e.category, source: "catalog", slug: e.id, catalogId: e.id,
    launch: { transport: e.transport, command: e.command ?? "", args, url: e.url ?? "", env: e.env ?? [] }, arg };
}

export function fromRegistry(r: S["RegistryServer"], taken: Set<string>): Cand {
  const short = r.title || (r.name.split("/").pop() ?? r.name);
  return { key: "r:" + r.name, name: short, blurb: r.description || r.name, source: "registry", slug: slugify(r.name, taken), repo: r.repository, iconUrl: r.icon,
    meta: { publisher: r.publisher ?? "", updated: r.updated ?? null, hosted: r.launch.transport === "http" },
    launch: { transport: r.launch.transport, command: r.launch.command ?? "", args: r.launch.args ?? [], url: r.launch.url ?? "", env: r.launch.env ?? [] } };
}

export function Tile({ name, icon, src, lg }: { name: string; icon?: string; src?: string | null; lg?: boolean }) {
  return <UITile label={name} icon={icon} src={src} size={lg ? 56 : 40} />;
}

export const parseEnv = (s: string) => Object.fromEntries(s.split("\n").map((l) => l.trim()).filter((l) => l.includes("=")).map((l) => { const i = l.indexOf("="); return [l.slice(0, i).trim(), l.slice(i + 1).trim()]; }));
export const toolsLabel = (n: number) => (n === 1 ? "1 tool" : `${n} tools`);
export const commandLine = (l: Launch) => (l.transport === "http" ? l.url : [l.command, ...l.args].join(" "));
