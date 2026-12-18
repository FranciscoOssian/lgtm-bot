import { api, S } from "@/lib/api";
import { signIn } from "@/lib/oauth/signin";
import type { Submit } from "./ConnectSheet";

/** Create a connector and connect it. Sign-in connectors leave the app for the service and finish on /oauth/callback; `resume` is then
 * sent as a message where the user came from (the chat that showed the card). Returns the server, or null when the browser is leaving. */
export async function addConnector(s: Submit, resume?: string): Promise<S["McpServerOut"] | null> {
  const http = s.launch.transport === "http";
  const created = await api.post("/api/mcp/servers", { json: { slug: s.slug, name: s.name, description: s.description.slice(0, 300), transport: s.launch.transport, command: http ? null : s.launch.command, args: http ? [] : s.launch.args, url: http ? s.launch.url : null, env: s.env, catalog_id: s.catalogId ?? null } as S["McpIn"] });
  if (s.oauth) {
    try { await signIn(created, s.oauth, resume); } catch (e) { await api.delete("/api/mcp/servers/{mid}", { path: { mid: created.id } }).catch(() => {}); throw e; }
    return null;
  }
  const r = await api.post("/api/mcp/servers/{mid}/connect", { path: { mid: created.id } });
  if (r.status === "error") { await api.delete("/api/mcp/servers/{mid}", { path: { mid: created.id } }).catch(() => {}); throw new Error(r.last_error ?? "Couldn't connect"); }
  return r;
}
