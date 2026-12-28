// BFF: the only door from the browser to the Python backend. Adds the API key server-side; streams SSE through untouched.
import { NextRequest } from "next/server";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

const BACKEND = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";
const KEY = process.env.BACKEND_API_KEY ?? "";

async function proxy(req: NextRequest, ctx: { params: Promise<{ path: string[] }> }) {
  const { path } = await ctx.params;
  if (!KEY) return new Response("BACKEND_API_KEY missing in the environment (run ./setup.sh)", { status: 500 });
  if (path.some((p) => p === ".." || p === ".")) return new Response("bad path", { status: 400 });
  const url = `${BACKEND}/api/${path.map(encodeURIComponent).join("/")}${req.nextUrl.search}`;
  const hasBody = !["GET", "HEAD"].includes(req.method);
  const workspace = req.cookies.get("workspace")?.value; // chosen in the app; absent = the first Workspace
  let upstream: Response;
  try {
    upstream = await fetch(url, {
      method: req.method,
      headers: { "X-API-Key": KEY, "Content-Type": req.headers.get("content-type") ?? "application/json", ...(workspace ? { "X-Workspace-Id": workspace } : {}) },
      body: hasBody ? await req.arrayBuffer() : undefined,
      signal: req.signal,
      cache: "no-store",
    });
  } catch {
    return Response.json({ detail: "Backend unreachable (" + BACKEND + "). Is it running?" }, { status: 502 });
  }
  const headers = new Headers();
  for (const h of ["content-type", "cache-control", "content-disposition"]) { const v = upstream.headers.get(h); if (v) headers.set(h, v); }
  headers.set("X-Accel-Buffering", "no");
  return new Response(upstream.body, { status: upstream.status, headers });
}

export { proxy as GET, proxy as POST, proxy as PUT, proxy as PATCH, proxy as DELETE };
