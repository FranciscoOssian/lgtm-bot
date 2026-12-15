// Zero-dependency test double of the backend contract (docs/api/openapi.v1.json).
// Serves what the UI loads + a scripted chat SSE run. Used by `npm run verify`. NOT a source of truth: the OpenAPI snapshot is.
import http from "node:http";

const PORT = Number(process.env.MOCK_PORT ?? 4010);
const now = () => new Date().toISOString();
const MAIN = "main-1", CH = "ch-1";
const state = {
  convs: [{ id: CH, kind: "channel", title: "Job search", pinned: false, model_config_id: null, updated_at: now(), todos: [] }],
  messages: { [MAIN]: [], [CH]: [{ id: "m1", role: "user", text: "Find three remote roles", reasoning: "", tool_calls: [], attachments: [], created_at: now() }, { id: "m2", role: "assistant", text: "Here are **three** options:\n\n1. A\n2. B\n3. C\n\n```ts\nconst x = 1;\n```", reasoning: "", tool_calls: [{ id: "t1", name: "web_fetch", args: { url: "https://example.com" }, result: "ok", is_error: false, duration_ms: 120 }], attachments: [], created_at: now(), model: "demo", usage: { input: 120, output: 80, cached: 0, cost: 0.0004, duration_ms: 900 } }] },
  runs: {}, rules: { files_read: "allow", files_write: "ask", commands: "block", web: "allow", connectors_read: "allow", connectors_write: "ask", schedule: "ask" },
  agent: { name: "Agent", paused: false }, brief: false,
};
const json = (res, body, code = 200) => { res.writeHead(code, { "content-type": "application/json" }); res.end(JSON.stringify(body)); };
const readBody = (req) => new Promise((r) => { let b = ""; req.on("data", (c) => (b += c)); req.on("end", () => r(b ? JSON.parse(b) : {})); });

const models = [{ id: "mod1", provider_id: "p1", model_id: "demo-chat", label: "Demo chat", tier: "default", context_window: 128000, max_output: 8192, price_in: 0.3, price_out: 1.2, price_cached: 0.03, supports_tools: true, enabled: true, params: {} }];
const home = () => ({ paused: state.agent.paused, main_id: MAIN, pending_approvals: 1, unread: 1, running: [], brief: { enabled: state.brief, latest: state.brief ? { at: now(), text: "**Today:** 2 decisions waiting." } : null },
  upcoming: [{ id: "tk1", title: "Weekly review", next_run_at: new Date(Date.now() + 3600e3).toISOString() }], updates: [{ id: "n1", title: "Finished research", body: "Three options saved.", ts: now(), read: false, link: "/c/" + CH }] });

const sse = (res, events) => {
  res.writeHead(200, { "content-type": "text/event-stream", "cache-control": "no-cache" });
  let i = 0; const t = setInterval(() => { if (i >= events.length) { clearInterval(t); return res.end(); } res.write(`data: ${JSON.stringify(events[i++])}\n\n`); }, 120);
  res.on("close", () => clearInterval(t));
};

const routes = [
  ["GET", /^\/api\/home$/, () => home()],
  ["GET", /^\/api\/approvals$/, () => [{ id: "t9", run_id: "r9", conversation_id: CH, name: "bash", args: "ls -la", title: "Job search", ts: Date.now() / 1000, unattended: true, where: "/c/" + CH }]],
  ["GET", /^\/api\/models$/, () => models],
  ["GET", /^\/api\/providers$/, () => [{ id: "p1", name: "Demo", kind: "openai", base_url: "http://demo", key_hint: "…1234", enabled: true }]],
  ["GET", /^\/api\/presets$/, () => [{ name: "DeepSeek", kind: "openai", base_url: "https://api.deepseek.com", hint: "" }]],
  ["GET", /^\/api\/conversations$/, () => state.convs],
  ["GET", /^\/api\/main$/, () => ({ id: MAIN, kind: "main", title: "Main", pinned: false, model_config_id: null, updated_at: now(), todos: [] })],
  ["GET", /^\/api\/conversations\/([^/]+)$/, (m) => ({ ...(state.convs.find((c) => c.id === m[1]) ?? { id: m[1], kind: m[1] === MAIN ? "main" : "channel", title: "Main", pinned: false, model_config_id: null, updated_at: now(), todos: [] }), messages: state.messages[m[1]] ?? [], active_run_id: null })],
  ["POST", /^\/api\/conversations$/, async (m, req) => { const b = await readBody(req); const c = { id: "ch-" + (state.convs.length + 1), kind: "channel", title: b.title ?? "New channel", pinned: false, model_config_id: null, updated_at: now(), todos: [] }; state.convs.push(c); state.messages[c.id] = []; return c; }],
  ["DELETE", /^\/api\/conversations\/([^/]+)$/, (m) => { state.convs = state.convs.filter((c) => c.id !== m[1]); return { ok: true }; }],
  ["POST", /^\/api\/conversations\/([^/]+)\/messages$/, async (m, req) => { const b = await readBody(req); (state.messages[m[1]] ??= []).push({ id: "u" + Date.now(), role: "user", text: b.text, reasoning: "", tool_calls: [], attachments: [], created_at: now() }); const rid = "run-" + Date.now(); state.runs[rid] = m[1]; return { run_id: rid, conversation_id: m[1] }; }],
  ["GET", /^\/api\/config\/rules$/, () => state.rules],
  ["PUT", /^\/api\/config\/rules$/, async (m, req) => (state.rules = await readBody(req))],
  ["GET", /^\/api\/config\/agent$/, () => state.agent],
  ["PUT", /^\/api\/config\/agent$/, async (m, req) => (state.agent = { ...state.agent, ...(await readBody(req)) })],
  ["GET", /^\/api\/config\/roles$/, () => ({ chat: null, reasoning: null, extraction: null, summarization: null, embedding: null })],
  ["GET", /^\/api\/config\/routing$/, () => ({ auto: false })],
  ["GET", /^\/api\/config\/stt$/, () => ({ provider: "deepgram", language: "pt-BR", model: "nova-3", key_hint: "" })],
  ["GET", /^\/api\/notifications$/, () => [{ id: "n1", title: "Finished research", body: "Three options saved.", ts: now(), read: false, link: "/c/" + CH }]],
  ["POST", /^\/api\/notifications\/read$/, () => ({ ok: true })],
  ["GET", /^\/api\/tasks$/, () => [{ id: "tk1", title: "Weekly review", prompt: "Review the week and plan the next", trigger_type: "cron", cron: "0 9 * * 1", timezone: "UTC", deliver: "main", enabled: true, status: "idle", failures: 0, next_run_at: new Date(Date.now() + 3600e3).toISOString(), last_run_at: null, run_at: null, interval_seconds: null, max_iterations: 15, token_budget: 150000, model_config_id: null, created_at: now(), webhook_path: null }]],
  ["GET", /^\/api\/mcp\/servers$/, () => []],
  ["GET", /^\/api\/mcp\/catalog$/, () => ({ note: "Demo catalog", entries: [{ id: "fs", name: "Filesystem", category: "files", description: "Read and write local files", transport: "stdio", command: "npx", args: ["-y", "x", "/path/dir"], env: [], url: null, auth: "none", verified: false, installed: null }] })],
  ["GET", /^\/api\/memories$/, () => [{ id: "mem1", kind: "profile", text: "Prefers short answers.", source: "chat", created_at: now(), embedded: false, invalidated: false, project: null, score: null }]],
  ["GET", /^\/api\/events$/, () => [{ id: 1, type: "model_call", scope_type: "run", scope_id: "r1", ts: now(), payload: { model: "demo", ms: 900 } }]],
  ["GET", /^\/api\/usage\/summary$/, () => ({ by_day: [{ day: "2026-01-01", tokens: 1200, cost: 0.01 }, { day: "2026-01-02", tokens: 3000, cost: 0.03 }], by_model: [{ provider: "Demo", model: "demo-chat", purpose: "chat", calls: 4, input: 800, output: 400, cached: 0, avg_ms: 900, cost: 0.04 }], recent: [{ ts: now(), model: "demo-chat", purpose: "chat", input: 200, output: 100, duration_ms: 800, cost: 0.01 }] })],
  ["GET", /^\/api\/files$/, () => [{ path: "notes.md", dir: false, size: 120 }]],
  ["GET", /^\/api\/runs\/([^/]+)\/stream$/, (m, req, res) => {
    const cid = state.runs[m[1]] ?? MAIN, mid = "a" + Date.now();
    sse(res, [{ type: "run_start", run_id: m[1] }, { type: "assistant_start", message_id: mid, model: "demo" }, { type: "text_delta", delta: "Sure — " }, { type: "text_delta", delta: "on it." },
      { type: "usage", message_id: mid, input: 10, output: 5, cached: 0, cost: 0.0001, duration_ms: 400 }, { type: "done", status: "completed" }]);
    (state.messages[cid] ??= []).push({ id: mid, role: "assistant", text: "Sure — on it.", reasoning: "", tool_calls: [], attachments: [], created_at: now(), model: "demo" });
    return "STREAM";
  }],
];

http.createServer(async (req, res) => {
  const url = new URL(req.url, "http://x");
  for (const [method, re, fn] of routes) {
    const m = url.pathname.match(re);
    if (req.method === method && m) { const out = await fn(m, req, res); if (out !== "STREAM") json(res, out); return; }
  }
  json(res, { detail: `mock: no route for ${req.method} ${url.pathname}` }, 404);
}).listen(PORT, "127.0.0.1", () => console.log(`mock-api on http://127.0.0.1:${PORT}`));
