import { api, S } from "@/lib/api";
import { callbackUrl, queueComposioPending, signIn } from "@/lib/oauth/signin";
import type { Submit } from "./ConnectSheet";

/** Create a connector and connect it. Sign-in connectors leave the app for the service and finish on /oauth/callback; `resume` is then
 * sent as a message where the user came from (the chat that showed the card). Returns the server, or null when the browser is leaving. */
export async function addConnector(s: Submit, resume?: string): Promise<S["McpServerOut"] | null> {
  if (s.provider === "composio" && s.providerRef) {
    const r = await api.post("/api/integrations/connect", { json: { provider: "composio", provider_ref: s.providerRef, redirect_uri: callbackUrl(), name: s.name, description: s.description.slice(0, 300) } });
    if (r.status === "error") throw new Error(r.error ?? "Couldn't start sign-in");
    if (r.redirect_url) {
      queueComposioPending({ pending_id: r.pending_id ?? "", connection_id: r.connection?.id, name: s.name, back: window.location.pathname, resume });
      window.location.assign(r.redirect_url);
      return null;
    }
    if (r.status === "connected") return r.connection ?? null;
    throw new Error("Couldn't start sign-in");
  }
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
