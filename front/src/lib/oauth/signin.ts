import { api } from "@/lib/api";

/** Where the service sends the browser back. Must be registered at services that need your own OAuth client (Google). */
export const callbackUrl = () => (typeof window === "undefined" ? "" : window.location.origin + "/oauth/callback");
const KEY = "oauth.pending";

/** Ask the back-end for the sign-in URL and leave the app for it. The callback page finishes the job and comes back. */
export async function signIn(server: { id: string; name: string }, client?: { client_id?: string; client_secret?: string }) {
  const { url } = await api.post("/api/mcp/servers/{mid}/oauth/start", { path: { mid: server.id }, json: { redirect_uri: callbackUrl(), client_id: client?.client_id || null, client_secret: client?.client_secret || null } });
  try { sessionStorage.setItem(KEY, JSON.stringify({ id: server.id, name: server.name, back: window.location.pathname })); } catch { /* private mode */ }
  window.location.assign(url);
}

export function pending(): { id: string; name: string; back: string } | null {
  try { const v = sessionStorage.getItem(KEY); sessionStorage.removeItem(KEY); return v ? JSON.parse(v) : null; } catch { return null; }
}
