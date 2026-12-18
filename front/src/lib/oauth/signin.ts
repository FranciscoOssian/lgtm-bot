import { api } from "@/lib/api";

/** Where the service sends the browser back. Must be registered at services that need your own OAuth client (Google). */
export const callbackUrl = () => (typeof window === "undefined" ? "" : window.location.origin + "/oauth/callback");
const KEY = "oauth.pending";

/** Ask the back-end for the sign-in URL and leave the app for it. The callback page finishes the job and comes back. */
export async function signIn(server: { id: string; name: string }, client?: { client_id?: string; client_secret?: string }, resume?: string) {
  const { url } = await api.post("/api/mcp/servers/{mid}/oauth/start", { path: { mid: server.id }, json: { redirect_uri: callbackUrl(), client_id: client?.client_id || null, client_secret: client?.client_secret || null } });
  try { sessionStorage.setItem(KEY, JSON.stringify({ id: server.id, name: server.name, back: window.location.pathname, resume })); } catch { /* private mode */ }
  window.location.assign(url);
}

export function pending(): { id: string; name: string; back: string; resume?: string } | null {
  try { const v = sessionStorage.getItem(KEY); sessionStorage.removeItem(KEY); return v ? JSON.parse(v) : null; } catch { return null; }
}

/** A message to send in a chat once the page at `path` opens (after coming back from a sign-in). */
const RESUME = "chat.resume";
export function queueResume(path: string, text: string) { try { sessionStorage.setItem(RESUME, JSON.stringify({ path, text, at: Date.now() })); } catch { /* */ } }
export function takeResume(path: string): string | null {
  try { const v = JSON.parse(sessionStorage.getItem(RESUME) ?? "null"); if (!v || v.path !== path || Date.now() - v.at > 10 * 60e3) return null; sessionStorage.removeItem(RESUME); return v.text; } catch { return null; }
}
