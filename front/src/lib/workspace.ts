/** The active Workspace lives in a cookie so that every request (also streams and download links) carries it. */
const COOKIE = "workspace";
export const DEFAULT_WORKSPACE = "default";
export const CHANGED_KEY = "workspace-changed"; // tells the other tabs

export function currentWorkspace(): string {
  if (typeof document === "undefined") return DEFAULT_WORKSPACE;
  const m = document.cookie.match(/(?:^|; )workspace=([^;]*)/);
  return m ? decodeURIComponent(m[1]) : DEFAULT_WORKSPACE;
}

/** Full page load on purpose: nothing loaded for the previous Workspace, or still in flight, survives it. */
export function switchWorkspace(id: string, to = "/") {
  document.cookie = `${COOKIE}=${encodeURIComponent(id)}; path=/; max-age=31536000; samesite=lax`;
  try { localStorage.setItem(CHANGED_KEY, `${id}:${Date.now()}`); } catch { /* private mode */ }
  window.location.assign(to);
}
