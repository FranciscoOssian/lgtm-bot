// Zero-dependency test double of the backend contract (docs/api/openapi.v1.json).
// Serves what the UI loads + a scripted chat SSE run. Used by `npm run verify`. NOT a source of truth: the OpenAPI snapshot is.
import http from "node:http";

const PORT = Number(process.env.MOCK_PORT ?? 4010);
const now = () => new Date().toISOString();
const MAIN = "main-1", CH = "ch-1";
const DEMO_TOOLS = [{ name: "read_file", description: "Read a file", readonly: true }, { name: "write_file", description: "Write a file", readonly: false }];
// Connector registry (lgtm-bot.registry/v1, see docs/registry.md), already in the shape the back-end serves.
const E = (id, name, category, tagline, connect, extra = {}) => ({ id, name, tagline, description: extra.desc ?? (tagline + " Demo entry."), icon: extra.icon ?? null, publisher: { name: extra.pub ?? name, url: null }, official: extra.official ?? true, verified: "manual", category, tools: extra.tools ?? [],
  links: { docs: "https://example.com/docs", support: null, privacy: null }, connect: { transport: "stdio", url: null, url_template: null, auth: "none", oauth_registration: null, headers: [], setup: null, made_for: null, command: "npx", args: ["-y", "@demo/" + id], ...connect }, installed: null });
const HTTP = (url, more = {}) => ({ transport: "http", command: null, args: [], url, ...more });
const REGISTRY = [
  E("google-drive", "Google Drive", "files", "Search, read, and upload files", HTTP("https://drivemcp.googleapis.com/mcp/v1", { auth: "oauth", oauth_registration: "client_required", setup: "Needs your own Google OAuth client." }), { pub: "Google", tools: ["search_files", "read_file_content", "create_file", "copy_file", "share_file", "trash_file", "update_file", "get_file_metadata", "list_recent_files", "download_file_content"] }),
  E("notion", "Notion", "notes", "Search and edit your Notion pages", HTTP("https://mcp.notion.com/mcp", { auth: "oauth" }), { tools: ["notion-search", "notion-fetch"], icon: "/icons/icon-192.png" }),
  E("figma", "Figma", "design", "Inspect design files from the JSON catalog", HTTP("https://mcp.figma.com/mcp", { auth: "oauth" }), { icon: "/icons/icon-192.png", desc: "Inspect **Figma** files, frames and comments from the JSON catalog.\n\n- Frames\n- Comments" }),
  E("github", "GitHub", "dev", "Repos, issues and pull requests", HTTP("https://api.example/mcp", { auth: "api_key", headers: ["Authorization"], setup: "Create a personal access token and enter it as: Bearer <token>." })),
  E("fetch", "Web Fetch", "web", "Read any web page as clean text", { command: "uvx", args: ["mcp-server-fetch"] }, { pub: "Model Context Protocol", tools: ["fetch"] }),
  E("filesystem", "Filesystem", "files", "Read and write files in one folder", { args: ["-y", "@demo/fs", "/path/to/allowed/dir"] }, { pub: "Model Context Protocol" }),
  E("deepwiki", "DeepWiki", "docs", "Ask questions about any public GitHub repository", HTTP("https://mcp.example/deepwiki"), { pub: "Cognition", tools: ["read_wiki_structure", "read_wiki_contents", "ask_question"] }),
  E("playwright", "Playwright Browser", "web", "Drive a real browser", {}, { pub: "Microsoft" }),
  E("time", "Time & Timezones", "other", "Current time and time zone conversion", {}),
  E("linear", "Linear", "tasks", "Issues, projects and cycles", HTTP("https://mcp.linear.app/mcp", { auth: "oauth" })),
  E("git-tools", "Git Tools", "dev", "Hosted git helper", HTTP("https://git.example.com/mcp"), { official: false, pub: "Acme" }),
];
import { agentRoutes, spawnRun } from "./agents.mjs";
const CATS = { files: "Files & docs", notes: "Notes & knowledge", design: "Design", tasks: "Tasks & projects", dev: "Developer", web: "Web & search", docs: "Reference docs", other: "Other" };
const COMPOSIO = [
  { integration_key: "notion", name: "Notion", tagline: "Search and edit your Notion pages", description: "Pages, databases and search in Notion.", icon: "/icons/maskable-512.png", category: "notes", publisher: "Notion", official: false, provider: "composio", provider_ref: "notion", connection_provider: "composio", auth_kind: "composio_link", signin: true, tools_count: 17 },
  { integration_key: "figma", name: "Figma", tagline: "Read design files and comments", description: "Inspect Figma files, frames and comments.", icon: "/icons/maskable-512.png", category: "design", publisher: "Figma", official: false, provider: "composio", provider_ref: "figma", connection_provider: "composio", auth_kind: "composio_link", signin: true, tools_count: 12 },
];
const POPULAR = ["google-drive", "notion", "github", "fetch", "deepwiki", "playwright"];
const state = {
  cardRuns: {}, agentRuns: {}, agents: [],
  registryUrl: "https://gist.githubusercontent.com/demo/raw/registry.json",
  convs: [{ id: CH, kind: "channel", title: "Job search", pinned: false, model_config_id: null, updated_at: now(), todos: [] }],
  messages: { [MAIN]: [], [CH]: [
    { id: "m1", role: "user", text: "Find three remote roles", reasoning: "", tool_calls: [], attachments: [], created_at: now() },
    { id: "m2a", role: "assistant", text: "", reasoning: "I should search first.", tool_calls: [{ id: "t0", name: "list_dir", args: { path: "." }, result: "vagas/", is_error: false, duration_ms: 12 }], attachments: [], created_at: now(), model: "demo", usage: { input: 900, output: 40, cached: 0, cost: 0, duration_ms: 500 } },
    { id: "m2b", role: "assistant", text: "Let me open the listing.", reasoning: "", tool_calls: [{ id: "t1", name: "web_fetch", args: { url: "https://example.com" }, result: "ok", is_error: false, duration_ms: 120 }], attachments: [], created_at: now(), model: "demo", usage: { input: 1000, output: 30, cached: 800, cost: 0, duration_ms: 600 } },
    { id: "m2", role: "assistant", text: "Here are **three** options:\n\n1. A\n2. B\n3. C\n\n```ts\nconst x = 1;\n```", reasoning: "", tool_calls: [], attachments: [], created_at: now(), model: "demo", usage: { input: 1200, output: 80, cached: 900, cost: 0.0004, duration_ms: 900 } },
    { id: "m3", role: "user", text: "Now check five more sites", reasoning: "", tool_calls: [], attachments: [], created_at: now() },
    { id: "m4", role: "assistant", text: "", reasoning: "", tool_calls: [{ id: "t2", name: "web_fetch", args: { url: "https://example.org" }, result: "timeout", is_error: true, duration_ms: 3000 }], attachments: [], created_at: now(), model: "demo", usage: { input: 1300, output: 20, cached: 0, cost: 0, duration_ms: 400, stop: "max_iterations" } },
  ] },
  runs: {}, askRuns: {}, splitRuns: {}, waiters: {}, drafts: {}, callRuns: {}, activeRuns: {}, rules: { files_read: "allow", files_write: "ask", commands: "block", web: "allow", connectors_read: "allow", connectors_write: "ask", schedule: "ask" },
  agent: { name: "Agent", paused: false }, brief: false,
  mcp: [
    { id: "m0", slug: "time", name: "Time & Timezones", description: "", transport: "stdio", command: "npx", args: ["-y", "@demo/time"], url: null, env_keys: [], enabled: true, status: "connected", last_error: null, tools: DEMO_TOOLS, tool_policy: {}, catalog_id: "time", provider: "mcp", provider_ref: "time", integration_key: "time", tools_count: 2, icon: null, category: "other" },
    { id: "m1", slug: "broken", name: "Broken demo", description: "", transport: "stdio", command: "nope", args: [], url: null, env_keys: [], enabled: false, status: "error", last_error: "spawn nope ENOENT", tools: [], tool_policy: {}, catalog_id: null, provider: "mcp", provider_ref: null, integration_key: "broken", tools_count: 0, icon: null, category: null },
  ],
};
const json = (res, body, code = 200) => { res.writeHead(code, { "content-type": "application/json" }); res.end(JSON.stringify(body)); };
const readBody = (req) => new Promise((r) => { let b = ""; req.on("data", (c) => (b += c)); req.on("end", () => r(b ? JSON.parse(b) : {})); });
const providersOut = () => [
  { id: "json", name: "JSON Registry", configured: true, state: "ready", detail: null },
  { id: "composio", name: "Composio", configured: true, state: "ready", detail: null },
];
const categoriesOut = (prov) => {
  const counts = {};
  const add = (items, catOf) => items.forEach((e) => { const c = catOf(e); if (c) counts[c] = (counts[c] ?? 0) + 1; });
  if (!prov || prov === "json") add(REGISTRY, (e) => e.category);
  if (!prov || prov === "composio") add(COMPOSIO, (e) => e.category);
  return Object.entries(counts).map(([id, count]) => ({ id, label: CATS[id] ?? id, count }));
};
const registryConfigOut = () => {
  const urls = state.registryUrls ?? (state.registryUrl ? [state.registryUrl] : []);
  return {
    sources: urls.map((url) => ({ url, source: state.registryUrls ? "ui" : "env", state: "ready", detail: null, entries: REGISTRY.length, updated_at: new Date(Date.now() - 2 * 3600e3).toISOString() })),
    env_url: "https://gist.githubusercontent.com/demo/raw/registry.json", state: "ready", detail: null, entries: REGISTRY.length,
    updated_at: new Date(Date.now() - 2 * 3600e3).toISOString(),
  };
};
const composioInstalled = (ref) => state.mcp.find((x) => x.provider === "composio" && x.provider_ref === ref)?.status ?? null;
const composioItem = (it) => ({ ...it, installed: composioInstalled(it.provider_ref), providers: [{ provider: "composio", provider_ref: it.provider_ref, connection_provider: "composio", name: it.name, auth_kind: it.auth_kind, signin: true, official: false, installed: composioInstalled(it.provider_ref), icon: it.icon, category: it.category, tagline: it.tagline, description: it.description, publisher: it.publisher }] });
const jsonItem = (e) => { const st = state.mcp.find((x) => (x.provider ?? "mcp") !== "composio" && x.catalog_id === e.id)?.status ?? null;
  return { integration_key: e.id, name: e.name, tagline: e.tagline, description: e.description, icon: e.icon, category: e.category, publisher: e.publisher.name, official: e.official,
    provider: "json", provider_ref: e.id, connection_provider: "mcp", auth_kind: e.connect.auth, signin: e.connect.auth === "oauth", installed: st,
    providers: [{ provider: "json", provider_ref: e.id, connection_provider: "mcp", name: e.name, auth_kind: e.connect.auth, signin: e.connect.auth === "oauth", official: e.official, installed: st, icon: e.icon, category: e.category, tagline: e.tagline, description: e.description, publisher: e.publisher.name }] }; };

const models0 = [{ id: "mod1", provider_id: "p1", model_id: "demo-chat", label: "Demo chat", tier: "default", context_window: 128000, max_output: 8192, price_in: 0.3, price_out: 1.2, price_cached: 0.03, supports_tools: true, enabled: true, params: {} }];
state.models = models0; state.providers = [{ id: "p1", name: "Demo", kind: "openai", base_url: "http://demo", key_hint: "…1234", enabled: true }];
state.tasks = [
  { id: "tk1", title: "Weekly review", prompt: "Review the week and plan the next", trigger_type: "cron", cron: "0 9 * * 1", interval_seconds: null, run_at: null, next_run_at: new Date(Date.now() + 3600e3).toISOString(), timezone: "UTC", deliver: "main", enabled: true, status: "completed", max_iterations: 15, token_budget: 150000, model_config_id: null, failures: 0, last_run_at: now(), created_at: now(), webhook_path: null },
  { id: "tk2", title: "Morning brief", prompt: "Plan my day", trigger_type: "cron", cron: "30 8 * * 1-5", interval_seconds: null, run_at: null, next_run_at: new Date(Date.now() + 20 * 3600e3).toISOString(), timezone: "UTC", deliver: "main", enabled: true, status: "failed", max_iterations: 15, token_budget: 150000, model_config_id: null, failures: 1, last_run_at: now(), created_at: now(), webhook_path: null },
];
const RUNS = (ok) => ok.map((s, i) => ({ id: "r" + i + Math.random(), status: s, output: s === "failed" ? "" : "Done: three items need you.", error: s === "failed" ? "Provider timed out" : null, conversation_id: CH, usage: {}, started_at: new Date(Date.now() - (ok.length - i) * 864e5).toISOString(), finished_at: now() }));
state.runs2 = { tk1: RUNS(["completed", "completed", "failed", "completed", "completed"]), tk2: RUNS(["completed", "failed", "failed"]) };
state.memories = [
  { id: "mem1", kind: "profile", text: "Prefers short answers, in Portuguese.", source: "user", created_at: now(), embedded: false, invalidated: false, project: null, score: null },
  { id: "mem2", kind: "project", text: "Building a personal agent: Python back end, Next.js front end.", source: "chat", created_at: now(), embedded: false, invalidated: false, project: null, score: null },
  { id: "mem3", kind: "semantic", text: "Gym every day from 19:00 to 20:30.", source: "chat", created_at: now(), embedded: false, invalidated: false, project: null, score: null },
];
const home = () => state.prettyHome ? state.prettyHome() : ({ paused: state.agent.paused, main_id: MAIN, pending_approvals: 1, unread: 1, running: [], brief: { enabled: state.brief, latest: state.brief ? { at: now(), text: "**Today:** 2 decisions waiting." } : null },
  upcoming: [{ id: "tk1", title: "Weekly review", next_run_at: new Date(Date.now() + 3600e3).toISOString() }], updates: [{ id: "n1", title: "Finished research", body: "Three options saved.", ts: now(), read: false, link: "/c/" + CH }] });

const clearActive = (cid, rid) => { if (state.activeRuns[cid] === rid) delete state.activeRuns[cid]; };
const sse = (res, events, onEnd) => {
  res.writeHead(200, { "content-type": "text/event-stream", "cache-control": "no-cache" });
  let i = 0, t, ended = false;
  const end = () => { if (ended) return; ended = true; clearInterval(t); onEnd?.(); };
  t = setInterval(() => { if (i >= events.length) { end(); return res.end(); } res.write(`data: ${JSON.stringify(events[i++])}\n\n`); }, 120);
  res.on("close", end);
};

if (process.env.MOCK_PRETTY) (await import("./pretty.mjs")).default(state, { now, MAIN, CH });

const toneWav = (secs = 0.5) => { const sr = 16000, n = Math.floor(sr * secs), b = Buffer.alloc(44 + n * 2); b.write("RIFF", 0); b.writeUInt32LE(36 + n * 2, 4); b.write("WAVEfmt ", 8); b.writeUInt32LE(16, 16); b.writeUInt16LE(1, 20); b.writeUInt16LE(1, 22); b.writeUInt32LE(sr, 24); b.writeUInt32LE(sr * 2, 28); b.writeUInt16LE(2, 32); b.writeUInt16LE(16, 34); b.write("data", 36); b.writeUInt32LE(n * 2, 40);
  for (let i = 0; i < n; i++) b.writeInt16LE(Math.round(Math.sin((2 * Math.PI * 220 * i) / sr) * 8000 * Math.sin((Math.PI * i) / n)), 44 + i * 2); return b; };
const routes = [
  ["GET", /^\/api\/home$/, () => home()],
  ...agentRoutes(state, { now }),
  ["GET", /^\/api\/approvals$/, () => state.approvals ?? [{ id: "t9", run_id: "r9", conversation_id: "ch-2", name: "bash", args: "ls -la", title: "Job search", ts: Date.now() / 1000, unattended: true, where: "/c/ch-2" }]],
  ["GET", /^\/api\/conversations$/, () => state.convs],
  ["GET", /^\/__mock\/state$/, () => ({ drafts: Object.keys(state.drafts).length, deletedDrafts: state.deletedDrafts ?? 0, convs: state.convs.length, cancels: state.cancels ?? [], tts: state.tts ?? [], approvalCalls: state.approvalCalls ?? [] })],
  ["POST", /^\/__mock\/approvals$/, async (m, req) => { const b = await readBody(req); state.approvals = b.items ?? []; return { ok: true }; }],
  ["GET", /^\/api\/main$/, () => ({ id: MAIN, kind: "main", title: "Main", pinned: false, model_config_id: null, updated_at: now(), todos: [] })],
  ["GET", /^\/api\/conversations\/([^/]+)$/, (m) => ({ ...(state.convs.find((c) => c.id === m[1]) ?? state.drafts[m[1]] ?? { id: m[1], kind: m[1] === MAIN ? "main" : "channel", title: "Main", pinned: false, model_config_id: null, updated_at: now(), todos: [] }), messages: state.messages[m[1]] ?? [], active_run_id: null })],
  ["POST", /^\/api\/conversations$/, async (m, req) => { const b = await readBody(req); if (b.purpose === "task") { const d = { id: "draft-" + Date.now(), kind: "draft", title: "Task draft", pinned: false, model_config_id: null, updated_at: now(), todos: [] }; state.drafts[d.id] = d; state.messages[d.id] = []; return d; }
    const c = { id: "ch-" + (state.convs.length + 1), kind: "channel", title: b.title ?? "New channel", pinned: false, model_config_id: null, updated_at: now(), todos: [] }; state.convs.push(c); state.messages[c.id] = []; return c; }],
  ["DELETE", /^\/api\/conversations\/([^/]+)$/, (m) => { delete state.drafts[m[1]]; state.deletedDrafts = (state.deletedDrafts ?? 0) + (m[1].startsWith("draft-") ? 1 : 0); state.convs = state.convs.filter((c) => c.id !== m[1]); return { ok: true }; }],
  ["POST", /^\/api\/conversations\/([^/]+)\/messages$/, async (m, req) => { const b = await readBody(req), cid = m[1];
    (state.messages[cid] ??= []).push({ id: "u" + Date.now(), role: "user", text: b.text, reasoning: "", tool_calls: [], attachments: [], created_at: now() });
    if (state.activeRuns[cid] && state.runs[state.activeRuns[cid]] === cid) return { run_id: state.activeRuns[cid], conversation_id: cid };
    const rid = "run-" + Date.now(); state.runs[rid] = cid; state.activeRuns[cid] = rid;
    if (b.mode === "call") state.callRuns[rid] = b.text; else if (/approve/i.test(b.text)) state.askRuns[rid] = true; else if (/notion/i.test(b.text) && !/connected/i.test(b.text)) state.cardRuns[rid] = true; else if (/split tool/i.test(b.text)) state.splitRuns[rid] = true; else if (/spawn agents/i.test(b.text)) state.agentRuns[rid] = true;
    return { run_id: rid, conversation_id: cid }; }],
  ["GET", /^\/api\/config\/rules$/, () => state.rules],
  ["PUT", /^\/api\/config\/rules$/, async (m, req) => (state.rules = await readBody(req))],
  ["GET", /^\/api\/config\/agent$/, () => state.agent],
  ["PUT", /^\/api\/config\/agent$/, async (m, req) => (state.agent = { ...state.agent, ...(await readBody(req)) })],
  ["GET", /^\/api\/notifications$/, () => [{ id: "n1", title: "Finished research", body: "Three options saved.", ts: now(), read: false, link: "/c/" + CH }]],
  ["GET", /^\/api\/push\/config$/, (_m, req) => { const ep = new URL(req.url, "http://x").searchParams.get("endpoint"); return { enabled: true, public_key: "BEl62iUYgUivxIkv69yViEuiBIa-Ib9-SkvMeAtA3LFgDzkrxZJjSgSnfckjBJuBkr3qBUYIHBQFLXYp5Nksh8U", devices: (state.pushEndpoints ?? new Set()).size, subscribed: !!ep && (state.pushEndpoints ?? new Set()).has(ep) }; }],
  ["POST", /^\/api\/push\/subscribe$/, async (m, req) => { const b = await readBody(req); (state.pushEndpoints ??= new Set()).add(b.endpoint); return { id: "ps" + state.pushEndpoints.size, label: b.label ?? "Device", created_at: now(), last_seen_at: now() }; }],
  ["DELETE", /^\/api\/push\/subscribe$/, (_m, req) => { const ep = new URL(req.url, "http://x").searchParams.get("endpoint"); (state.pushEndpoints ??= new Set()).delete(ep); return { ok: true }; }],
  ["POST", /^\/api\/push\/unsubscribe$/, async (m, req) => { const b = await readBody(req); (state.pushEndpoints ??= new Set()).delete(b.endpoint); return { ok: true }; }],
  ["POST", /^\/api\/push\/test$/, () => ({ sent: (state.pushEndpoints ?? new Set()).size, failed: 0, removed: 0, errors: [] })],
  ["POST", /^\/api\/notifications\/read$/, () => ({ ok: true })],
  ["GET", /^\/api\/mcp\/registry$/, (m, req) => { const u = new URL(req.url, "http://x"), q = (u.searchParams.get("q") ?? "").toLowerCase(), cat = u.searchParams.get("category");
    const mark = (e) => ({ ...e, installed: state.mcp.find((x) => (x.provider ?? "mcp") !== "composio" && x.catalog_id === e.id)?.status ?? null });
    const ids = u.searchParams.get("ids");
    let items = ids ? ids.split(",").map((i) => REGISTRY.find((e) => e.id === i)).filter(Boolean) : REGISTRY.filter((e) => !cat || e.category === cat); if (!ids && q.length >= 2) items = items.filter((e) => (e.name + " " + e.tagline + " " + e.tools.join(" ")).toLowerCase().includes(q));
    const counts = {}; REGISTRY.forEach((e) => { counts[e.category] = (counts[e.category] ?? 0) + 1; });
    return { state: "ready", detail: null, total: items.length, categories: Object.entries(CATS).filter(([k]) => counts[k]).map(([id, label]) => ({ id, label, count: counts[id] })),
      popular: q.length < 2 && !cat ? POPULAR.map((i) => mark(REGISTRY.find((e) => e.id === i))) : [], items: items.map(mark) }; }],
  ["GET", /^\/api\/integrations\/providers$/, () => providersOut()],
  ["GET", /^\/api\/integrations\/search$/, (m, req) => { const u = new URL(req.url, "http://x"), q = (u.searchParams.get("q") ?? "").toLowerCase(), prov = u.searchParams.get("provider"), cat = u.searchParams.get("category");
    let items = [];
    if (!prov || prov === "json") items.push(...REGISTRY.filter((e) => (!q || (e.name + " " + e.tagline + " " + e.tools.join(" ")).toLowerCase().includes(q)) && (!cat || e.category === cat)).map(jsonItem));
    if (!prov || prov === "composio") items.push(...COMPOSIO.filter((e) => (!q || (e.name + " " + e.tagline + " " + e.description).toLowerCase().includes(q)) && (!cat || e.category === cat)).map(composioItem));
    return { items: items.slice(0, Number(u.searchParams.get("limit") ?? 50)), providers: providersOut(), categories: categoriesOut(prov) }; }],
  ["GET", /^\/api\/integrations\/resolve$/, (m, req) => { const u = new URL(req.url, "http://x"), refs = (u.searchParams.get("refs") ?? "").split(",").filter(Boolean);
    const groups = new Map();
    for (const raw of refs) { const i = raw.indexOf(":"), prov = i > 0 ? raw.slice(0, i) : "json", ref = i > 0 ? raw.slice(i + 1) : raw;
      let item = null;
      if (prov === "json") { const e = REGISTRY.find((x) => x.id === ref); if (e) item = jsonItem(e); }
      else if (prov === "composio") { const c = COMPOSIO.find((x) => x.provider_ref === ref); if (c) item = composioItem(c); }
      if (!item) continue;
      const g = groups.get(item.integration_key);
      if (g) { for (const o of item.providers) if (!g.providers.some((x) => x.provider === o.provider && x.provider_ref === o.provider_ref)) g.providers.push(o); if (!g.installed && item.installed) g.installed = item.installed; }
      else groups.set(item.integration_key, item);
    }
    return { items: [...groups.values()] }; }],
  ["POST", /^\/api\/integrations\/connect$/, async (m, req) => { const b = await readBody(req);
    const it = COMPOSIO.find((x) => x.provider_ref === b.provider_ref) ?? { integration_key: b.provider_ref, name: b.name ?? b.provider_ref, description: b.description ?? "", provider_ref: b.provider_ref, tools_count: 0 };
    let row = state.mcp.find((x) => x.provider === "composio" && x.provider_ref === b.provider_ref);
    if (!row) { row = { id: "cp" + Date.now(), slug: "composio-" + b.provider_ref, name: b.name ?? it.name, description: b.description ?? it.description, transport: "composio", command: null, args: [], url: null, env_keys: [], enabled: false, status: "configured", last_error: null, tools: [], tool_policy: {}, catalog_id: null, provider: "composio", provider_ref: b.provider_ref, integration_key: it.integration_key, tools_count: it.tools_count ?? 0, icon: it.icon ?? null, category: it.category ?? null, signin: "needed", signin_client: null }; state.mcp.push(row); }
    const pending_id = "cp-" + Math.random().toString(36).slice(2); (state.composioPending ??= {})[pending_id] = row.id;
    return { status: "pending", connection: row, redirect_url: "/oauth/callback?composio=1", pending_id }; }],
  ["POST", /^\/api\/integrations\/connect\/finish$/, async (m, req) => { const b = await readBody(req), mid = (state.composioPending ?? {})[b.pending_id], row = state.mcp.find((x) => x.id === mid);
    if (!row) return { status: "error", error: "Expired", connection: null, redirect_url: null, pending_id: null };
    delete state.composioPending[b.pending_id]; Object.assign(row, { status: "connected", enabled: true, signin: "signed_in", last_error: null, tools: [{ name: "search_pages", description: "Search pages", readonly: true }], tools_count: row.tools_count || 1 });
    return { status: "connected", connection: row, redirect_url: null, pending_id: null }; }],
  ["GET", /^\/api\/config\/registry$/, () => registryConfigOut()],
  ["PUT", /^\/api\/config\/registry$/, async (m, req) => { const b = await readBody(req);
    if (b.urls && b.urls.length) state.registryUrls = b.urls.filter(Boolean); else state.registryUrls = null;
    return registryConfigOut(); }],
  ["POST", /^\/api\/mcp\/servers\/([^/]+)\/oauth\/start$/, async (m, req) => { const b = await readBody(req); const sv = state.mcp.find((x) => x.id === m[1]); if (sv) sv.signin = "needed";
    return { url: b.redirect_uri + "?state=demo-" + m[1] + "&code=demo-code" }; }],   // the "service" signs you in at once
  ["POST", /^\/api\/oauth\/finish$/, async (m, req, res) => { const b = await readBody(req); const sv = state.mcp.find((x) => "demo-" + x.id === b.state);
    if (!sv) { json(res, { detail: { code: "signin_required", message: "Expired" } }, 400); return "STREAM"; } Object.assign(sv, { status: "connected", enabled: true, signin: "signed_in", signin_client: "dynamic", tools: [{ name: "search", description: "Search", readonly: true }, { name: "create_page", description: "Create a page", readonly: false }] }); return sv; }],
  ["GET", /^\/api\/mcp\/servers$/, () => state.mcp],
  ["POST", /^\/api\/mcp\/servers$/, async (m, req) => { const b = await readBody(req); const o = { id: "m" + (state.mcp.length + 1) + Date.now() % 1000, slug: b.slug, name: b.name, description: b.description ?? "", transport: b.transport, command: b.command ?? null, args: b.args ?? [], url: b.url ?? null, env_keys: Object.keys(b.env ?? {}), enabled: false, status: "disconnected", last_error: null, tools: [], tool_policy: {}, catalog_id: b.catalog_id ?? null, provider: "mcp", integration_key: b.catalog_id ?? null, tools_count: 0 }; state.mcp.push(o); return o; }],
  ["POST", /^\/api\/mcp\/servers\/([^/]+)\/connect$/, (m) => { const o = state.mcp.find((x) => x.id === m[1]); o.status = "connected"; o.enabled = true; o.tools = DEMO_TOOLS; return o; }],
  ["POST", /^\/api\/mcp\/servers\/([^/]+)\/disconnect$/, (m) => { const o = state.mcp.find((x) => x.id === m[1]); o.status = "disconnected"; o.enabled = false; return o; }],
  ["PATCH", /^\/api\/mcp\/servers\/([^/]+)$/, async (m, req) => { const o = state.mcp.find((x) => x.id === m[1]); Object.assign(o, await readBody(req)); return o; }],
  ["DELETE", /^\/api\/mcp\/servers\/([^/]+)$/, (m) => { state.mcp = state.mcp.filter((x) => x.id !== m[1]); return { ok: true }; }],
  ["GET", /^\/api\/tasks$/, () => state.tasks],
  ["POST", /^\/api\/tasks$/, async (m, req) => { const b = await readBody(req); const t = { ...state.tasks[0], ...b, id: "tk" + (state.tasks.length + 1) + Date.now() % 997, status: "pending", failures: 0, last_run_at: null, next_run_at: new Date(Date.now() + 7200e3).toISOString(), webhook_path: null }; state.tasks.push(t); state.runs2[t.id] = []; return t; }],
  ["PUT", /^\/api\/tasks\/([^/]+)$/, async (m, req) => { const t = state.tasks.find((x) => x.id === m[1]); Object.assign(t, await readBody(req)); return t; }],
  ["DELETE", /^\/api\/tasks\/([^/]+)$/, (m) => { state.tasks = state.tasks.filter((x) => x.id !== m[1]); return { ok: true }; }],
  ["POST", /^\/api\/tasks\/([^/]+)\/run$/, () => ({ started: true })],
  ["GET", /^\/api\/tasks\/([^/]+)\/runs$/, (m) => state.runs2[m[1]] ?? []],
  ["GET", /^\/api\/memories$/, (m, req) => { const u = new URL(req.url, "http://x"), q = (u.searchParams.get("q") ?? "").toLowerCase(); return state.memories.filter((x) => !q || x.text.toLowerCase().includes(q)); }],
  ["POST", /^\/api\/memories$/, async (m, req) => { const b = await readBody(req); const o = { id: "mem" + Date.now(), kind: b.kind ?? "semantic", text: b.text, source: "user", created_at: now(), embedded: false, invalidated: false, project: null, score: null }; state.memories.unshift(o); return o; }],
  ["PUT", /^\/api\/memories\/([^/]+)$/, async (m, req) => { const o = state.memories.find((x) => x.id === m[1]); Object.assign(o, await readBody(req)); return o; }],
  ["DELETE", /^\/api\/memories\/([^/]+)$/, (m) => { state.memories = state.memories.filter((x) => x.id !== m[1]); return { ok: true }; }],
  ["GET", /^\/api\/events$/, () => state.events ?? [
    { id: 4, type: "provider_error", scope_type: "run", scope_id: "r1", ts: now(), payload: { error: "timeout" } }, { id: 3, type: "approval", scope_type: "run", scope_id: "r1", ts: now(), payload: { tool: "bash" } },
    { id: 2, type: "run_end", scope_type: "conversation", scope_id: "ch-1", ts: now(), payload: { stop: "completed", input: 1200, output: 80 } }, { id: 5, type: "run_end", scope_type: "conversation", scope_id: "ch-1", ts: now(), payload: { stop: "max_iterations", input: 1300, output: 20 } }, { id: 6, type: "tool_call", scope_type: "conversation", scope_id: "ch-1", ts: now(), payload: { tool: "web_fetch" } }, { id: 1, type: "model_call", scope_type: "run", scope_id: "r1", ts: now(), payload: { model: "demo", ms: 900 } }]],
  ["GET", /^\/api\/usage\/summary$/, () => state.usage ?? ({ by_day: [1, 2, 3, 4, 5, 6, 7].map((d) => ({ day: "2026-01-0" + d, tokens: 1200 * d, cost: 0.01 * d })), by_model: [{ provider: "Demo", model: "demo-chat", purpose: "chat", calls: 9, input: 8000, output: 3000, cached: 100, avg_ms: 800, cost: 0.12 }, { provider: "Demo", model: "demo-small", purpose: "memory", calls: 4, input: 2000, output: 500, cached: 0, avg_ms: 300, cost: 0 }], recent: [] })],
  ["GET", /^\/api\/providers$/, () => state.providers],
  ["POST", /^\/api\/providers$/, async (m, req) => { const b = await readBody(req); const p = { id: "p" + (state.providers.length + 1), name: b.name, kind: b.kind, base_url: b.base_url, key_hint: "…" + String(b.api_key).slice(-4), enabled: true }; state.providers.push(p); return p; }],
  ["DELETE", /^\/api\/providers\/([^/]+)$/, (m) => { state.providers = state.providers.filter((x) => x.id !== m[1]); state.models = state.models.filter((x) => x.provider_id !== m[1]); return { ok: true }; }],
  ["GET", /^\/api\/providers\/([^/]+)\/remote-models$/, () => ["demo-chat-pro", "demo-reasoner", "demo-mini"]],
  ["GET", /^\/api\/presets$/, () => [{ name: "DeepSeek", kind: "openai", base_url: "https://api.deepseek.com", hint: "" }, { name: "OpenAI", kind: "openai", base_url: "https://api.openai.com/v1", hint: "" }, { name: "Anthropic", kind: "anthropic", base_url: "https://api.anthropic.com", hint: "" }]],
  ["GET", /^\/api\/models$/, () => state.models],
  ["POST", /^\/api\/models$/, async (m, req) => { const b = await readBody(req); const o = { ...b, id: "mod" + (state.models.length + 1) + Date.now() % 997, params: {}, enabled: true }; state.models.push(o); return o; }],
  ["PUT", /^\/api\/models\/([^/]+)$/, async (m, req) => { const o = state.models.find((x) => x.id === m[1]); Object.assign(o, await readBody(req)); return o; }],
  ["DELETE", /^\/api\/models\/([^/]+)$/, (m) => { state.models = state.models.filter((x) => x.id !== m[1]); return { ok: true }; }],
  ["POST", /^\/api\/models\/([^/]+)\/test$/, async () => { await new Promise((r) => setTimeout(r, 4200)); return { ok: true, reply: "ok", error: null }; }],
  ["GET", /^\/api\/config\/roles$/, () => state.roles ?? { chat: null, reasoning: null, extraction: null, summarization: null, embedding: null }],
  ["PUT", /^\/api\/config\/roles$/, async (m, req) => (state.roles = await readBody(req))],
  ["GET", /^\/api\/config\/routing$/, () => ({ auto: !!state.routing })],
  ["PUT", /^\/api\/config\/routing$/, async (m, req) => { const b = await readBody(req); state.routing = b.auto; return b; }],
  ["GET", /^\/api\/config\/stt$/, () => ({ provider: "deepgram", language: "pt-BR", model: "nova-3", key_hint: "" })],
  ["PUT", /^\/api\/config\/stt$/, async (m, req) => { const b = await readBody(req); return { provider: b.provider, language: b.language, model: b.model, key_hint: "…" }; }],
  ["GET", /^\/api\/stt\/status$/, () => ({ deepgram: { ready: false, detail: "no API key" }, whisper: { ready: true, detail: "" } })],
  ["POST", /^\/api\/brief$/, async (m, req) => { const b = await readBody(req); state.brief = !!b.enabled; return state.tasks[0]; }],
  ["GET", /^\/api\/files$/, () => [{ path: "notes.md", dir: false, size: 120 }]],
  ["GET", /^\/api\/tts\/status$/, () => ({ kokoro: { ready: true, detail: "" }, openai: { ready: false, detail: "no API key" }, elevenlabs: { ready: false, detail: "no API key" }, deepgram: { ready: false, detail: "no API key" } })],
  ["GET", /^\/api\/tts\/voices$/, () => ({ voices: ["pm_alex", "pf_dora", "am_michael", "af_heart"] })],
  ["GET", /^\/api\/config\/tts$/, () => ({ key_hints: state.ttsKeys ?? {}, openai_base: "", openai_model: "", elevenlabs_model: "" })],
  ["PUT", /^\/api\/config\/tts$/, async (m, req) => { const b = await readBody(req); state.ttsKeys = { ...(state.ttsKeys ?? {}), [b.provider]: "…" + String(b.api_key ?? "").slice(-4) }; return { key_hints: state.ttsKeys, openai_base: b.openai_base ?? "", openai_model: "", elevenlabs_model: "" }; }],
  ["POST", /^\/api\/tts\/kokoro\/download$/, () => ({ ok: true })],
  ["POST", /^\/api\/tts$/, async (m, req, res) => { const b = await readBody(req); (state.tts ??= []).push(b.text); res.writeHead(200, { "content-type": "audio/wav" }); res.end(toneWav(0.45)); return "STREAM"; }],
  ["POST", /^\/api\/runs\/([^/]+)\/cancel$/, (m) => { (state.cancels ??= []).push(m[1]); return { ok: true }; }],
  ["POST", /^\/api\/runs\/([^/]+)\/approvals\/([^/]+)$/, async (m, req) => { const b = await readBody(req); state.approvalCalls = [...(state.approvalCalls ?? []), { run_id: m[1], call_id: m[2], decision: b.decision }]; if (state.approvals) state.approvals = state.approvals.filter((a) => a.id !== m[2]); state.waiters[m[1]]?.(b.decision); return { ok: true }; }],
  ["GET", /^\/api\/runs\/([^/]+)\/stream$/, (m, req, res) => {
    if (state.callRuns[m[1]] !== undefined) { // a voice-call turn: spoken text, an approval when asked to deploy, end_call after a yes
      const text = state.callRuns[m[1]]; delete state.callRuns[m[1]]; const cid = state.runs[m[1]], mid = "v" + Date.now();
      res.writeHead(200, { "content-type": "text/event-stream", "cache-control": "no-cache" });
      res.on("close", () => clearActive(cid, m[1]));
      const w = (e) => res.write(`data: ${JSON.stringify(e)}\n\n`), say = (t, id = mid) => { w({ type: "assistant_start", message_id: id, model: "demo" }); t.split(/(?<=[.!?]) /).forEach((x) => w({ type: "text_delta", delta: x + " " })); };
      const end = (t) => { (state.messages[cid] ??= []).push({ id: mid, role: "assistant", text: t, reasoning: "", tool_calls: [], attachments: [], created_at: now(), model: "demo" }); w({ type: "done", stop_reason: "completed" }); clearActive(cid, m[1]); res.end(); };
      w({ type: "run_start", run_id: m[1] });
      if (/deploy/i.test(text)) {
        const call = { id: "cb" + mid, name: "bash", args: { command: "npm run build && vercel --prod" } };
        say("Vou publicar o portfólio."); w({ type: "tool_call", ...call }); w({ type: "approval_request", id: call.id, name: call.name, args: call.args, access: "exec" });
        state.waiters[m[1]] = (d) => { delete state.waiters[m[1]]; w({ type: "tool_result", id: call.id, result: d === "deny" ? "denied" : "deployed", is_error: d === "deny", duration_ms: 5 });
          const t = d === "deny" ? "Tudo bem, não publiquei. Quer mudar algo antes?" : "Publicado. Está no ar."; say(t, mid + "b"); end(t); };
      } else if (/(sim|yes).*(encerr|end|deslig)|pode desligar/i.test(text)) { say("Combinado. Até mais!"); w({ type: "call_end", reason: "user said yes" }); end("Combinado. Até mais!"); }
      else if (/slow tool/i.test(text)) { // a tool in progress while the user speaks: the run stays alive and answers the queued message
        const a1 = mid + "1", a2 = mid + "2", call = { id: "ct" + mid, name: "list_dir", args: { path: "." } };
        w({ type: "assistant_start", message_id: a1, model: "demo" });
        w({ type: "text_delta", delta: "Old speech one. Old speech two." });
        w({ type: "tool_call", ...call });
        (state.messages[cid] ??= []).push({ id: a1, role: "assistant", text: "Old speech one. Old speech two.", reasoning: "", tool_calls: [{ ...call, result: "notes.md", is_error: false }], attachments: [], created_at: now(), model: "demo" });
        setTimeout(() => {
          if (res.writableEnded || res.destroyed) return;
          w({ type: "tool_result", id: call.id, result: "notes.md", is_error: false, duration_ms: 1500 });
          w({ type: "assistant_start", message_id: a2, model: "demo" });
          w({ type: "text_delta", delta: "New answer to your message." });
          w({ type: "usage", message_id: a2, input: 10, output: 5, cached: 0, cost: 0, duration_ms: 100 });
          (state.messages[cid] ??= []).push({ id: a2, role: "assistant", text: "New answer to your message.", reasoning: "", tool_calls: [], attachments: [], created_at: now(), model: "demo" });
          w({ type: "done", stop_reason: "completed" });
          clearActive(cid, m[1]);
          res.end();
        }, 2500);
      }
      else { const t = "Achei três vagas novas de C sharp. A primeira é na Northwind. Quer que eu continue?"; say(t); end(t); }
      return "STREAM";
    }
    if (String(state.runs[m[1]]).startsWith("draft-")) { // the task chat: schedules a task and confirms in one line
      const cid = state.runs[m[1]], mid = "d" + Date.now(), call = { id: "sc" + mid, name: "schedule_task", args: { title: "C# jobs", prompt: "Find new remote C# jobs", trigger_type: "cron", cron: "0 8 * * 1-5" } };
      const dt = state.draftTask ?? { title: "C# jobs", cron: "0 8 * * 1-5", reply: "Scheduled: weekdays at 08:00." }; const t = { ...state.tasks[0], id: "tk" + Date.now() % 9973, title: dt.title, prompt: dt.title, cron: dt.cron, status: "pending", last_run_at: null }; state.tasks.push(t); state.runs2[t.id] = [];
      sse(res, [{ type: "run_start", run_id: m[1] }, { type: "assistant_start", message_id: mid, model: state.models[0].label }, { type: "tool_call", ...call }, { type: "tool_result", id: call.id, result: "scheduled", is_error: false, duration_ms: 3 },
        { type: "usage", message_id: mid, input: 300, output: 40, cached: 0, cost: 0, duration_ms: 100 }, { type: "assistant_start", message_id: mid + "b", model: state.models[0].label }, { type: "text_delta", delta: dt.reply },
        { type: "usage", message_id: mid + "b", input: 320, output: 10, cached: 0, cost: 0, duration_ms: 80 }, { type: "done", stop_reason: "completed" }], () => clearActive(cid, m[1]));
      state.messages[cid].push({ id: mid, role: "assistant", text: "", reasoning: "", tool_calls: [{ ...call, result: "scheduled", is_error: false }], attachments: [], created_at: now(), model: state.models[0].label, usage: { input: 300, output: 40, cached: 0, cost: 0, duration_ms: 100 } },
        { id: mid + "b", role: "assistant", text: dt.reply, reasoning: "", tool_calls: [], attachments: [], created_at: now(), model: state.models[0].label, usage: { input: 320, output: 10, cached: 0, cost: 0, duration_ms: 80 } });
      return "STREAM";
    }
    if (state.agentRuns[m[1]]) { delete state.agentRuns[m[1]]; const cid = state.runs[m[1]] ?? MAIN; return spawnRun(state, { res, sse, cid, rid: m[1], now, clearActive }); }
    if (state.splitRuns[m[1]]) { // a tool-only round, then the queued user message, then the answer (split turn)
      delete state.splitRuns[m[1]];
      const cid = state.runs[m[1]] ?? MAIN, mid = "p" + Date.now(), call = { id: "cs" + mid, name: "list_dir", args: { path: "." } };
      res.writeHead(200, { "content-type": "text/event-stream", "cache-control": "no-cache" });
      res.on("close", () => clearActive(cid, m[1]));
      const w = (e) => res.write(`data: ${JSON.stringify(e)}\n\n`);
      w({ type: "run_start", run_id: m[1] }); w({ type: "assistant_start", message_id: mid, model: "demo" }); w({ type: "tool_call", ...call });
      (state.messages[cid] ??= []).push({ id: mid, role: "assistant", text: "", reasoning: "", tool_calls: [{ ...call, result: "notes.md", is_error: false }], attachments: [], created_at: now(), model: "demo", usage: { input: 10, output: 5, cached: 0, cost: 0, duration_ms: 100 } });
      setTimeout(() => {
        if (res.writableEnded || res.destroyed) return;
        w({ type: "tool_result", id: call.id, result: "notes.md", is_error: false, duration_ms: 100 });
        w({ type: "assistant_start", message_id: mid + "b", model: "demo" }); w({ type: "text_delta", delta: "New answer to your split." });
        w({ type: "usage", message_id: mid + "b", input: 10, output: 5, cached: 0, cost: 0, duration_ms: 100 });
        (state.messages[cid] ??= []).push({ id: mid + "b", role: "assistant", text: "New answer to your split.", reasoning: "", tool_calls: [], attachments: [], created_at: now(), model: "demo", usage: { input: 10, output: 5, cached: 0, cost: 0, duration_ms: 100 } });
        w({ type: "done", stop_reason: "completed" }); clearActive(cid, m[1]); res.end();
      }, 2500);
      return "STREAM";
    }
    if (state.cardRuns[m[1]]) { // the agent needs an app that isn't connected: a connect card in the chat
      delete state.cardRuns[m[1]];
      const cid = state.runs[m[1]] ?? MAIN, mid = "k" + Date.now(), call = { id: "sg" + mid, name: "suggest_connector", args: { need: "Notion" } };
      const result = JSON.stringify({ card: [{ id: "notion", name: "Notion", official: true, signin: true, provider: "json", provider_ref: "notion", integration_key: "notion", providers: [{ provider: "json", provider_ref: "notion", connection_provider: "mcp", name: "Notion", auth_kind: "oauth", signin: true, official: true }, { provider: "composio", provider_ref: "notion", connection_provider: "composio", name: "Notion", auth_kind: "composio_link", signin: true, official: false }] }], note: "card shown" }), t = "Notion isn't connected yet. Sign in on the card below and I'll carry on.";
      sse(res, [{ type: "run_start", run_id: m[1] }, { type: "assistant_start", message_id: mid, model: "demo" }, { type: "tool_call", ...call }, { type: "tool_result", id: call.id, result, is_error: false, duration_ms: 2 },
        { type: "usage", message_id: mid, input: 200, output: 20, cached: 0, cost: 0, duration_ms: 100 }, { type: "assistant_start", message_id: mid + "b", model: "demo" }, { type: "text_delta", delta: t },
        { type: "usage", message_id: mid + "b", input: 220, output: 20, cached: 0, cost: 0, duration_ms: 100 }, { type: "done", stop_reason: "completed" }], () => clearActive(cid, m[1]));
      (state.messages[cid] ??= []).push({ id: mid, role: "assistant", text: "", reasoning: "", tool_calls: [{ ...call, result, is_error: false }], attachments: [], created_at: now(), model: "demo", usage: { input: 200, output: 20, cached: 0, cost: 0, duration_ms: 100 } },
        { id: mid + "b", role: "assistant", text: t, reasoning: "", tool_calls: [], attachments: [], created_at: now(), model: "demo", usage: { input: 220, output: 20, cached: 0, cost: 0, duration_ms: 100 } });
      return "STREAM";
    }
    if (state.askRuns[m[1]]) { // a run that stops for approval and continues after the user answers
      delete state.askRuns[m[1]];
      const cid = state.runs[m[1]] ?? MAIN, mid = "q" + Date.now(), call = { id: "ap" + mid, name: "list_dir", args: { path: ".", recursive: true } };
      res.writeHead(200, { "content-type": "text/event-stream", "cache-control": "no-cache" });
      res.on("close", () => clearActive(cid, m[1]));
      const w = (e) => res.write(`data: ${JSON.stringify(e)}\n\n`);
      w({ type: "run_start", run_id: m[1] }); w({ type: "assistant_start", message_id: mid, model: "demo" }); w({ type: "reasoning_delta", delta: "Check the files." });
      w({ type: "tool_call", ...call }); w({ type: "approval_request", id: call.id, name: call.name, args: call.args, access: "read" });
      state.waiters[m[1]] = (d) => { delete state.waiters[m[1]];
        w({ type: "tool_result", id: call.id, result: d === "deny" ? "denied" : "notes.md", is_error: d === "deny", duration_ms: 4 });
        w({ type: "usage", message_id: mid, input: 10, output: 5, cached: 0, cost: 0, duration_ms: 100 });
        const m2 = mid + "b"; w({ type: "assistant_start", message_id: m2, model: "demo" }); w({ type: "text_delta", delta: "Approved and done." });
        w({ type: "usage", message_id: m2, input: 10, output: 5, cached: 0, cost: 0, duration_ms: 100 }); w({ type: "done", stop_reason: "completed" }); clearActive(cid, m[1]); res.end();
        (state.messages[cid] ??= []).push({ id: mid, role: "assistant", text: "", reasoning: "Check the files.", tool_calls: [{ ...call, result: "notes.md", is_error: false }], attachments: [], created_at: now(), model: "demo", usage: { input: 10, output: 5, cached: 0, cost: 0, duration_ms: 100 } },
          { id: m2, role: "assistant", text: "Approved and done.", reasoning: "", tool_calls: [], attachments: [], created_at: now(), model: "demo", usage: { input: 10, output: 5, cached: 0, cost: 0, duration_ms: 100 } }); };
      return "STREAM";
    }
    const cid = state.runs[m[1]] ?? MAIN, mid = "a" + Date.now();
    const m1 = "a" + Date.now(), m2 = m1 + "b";
    sse(res, [{ type: "run_start", run_id: m[1] }, { type: "assistant_start", message_id: m1, model: "demo" }, { type: "reasoning_delta", delta: "Look at the files first." },
      { type: "tool_call", id: "tc" + m1, name: "list_dir", args: { path: "." } }, { type: "usage", message_id: m1, input: 10, output: 5, cached: 0, cost: 0, duration_ms: 200 },
      { type: "tool_result", id: "tc" + m1, result: "notes.md", is_error: false, duration_ms: 5 },
      { type: "assistant_start", message_id: m2, model: "demo" }, { type: "text_delta", delta: "Sure — " }, { type: "text_delta", delta: "on it." },
      { type: "usage", message_id: m2, input: 10, output: 5, cached: 0, cost: 0.0001, duration_ms: 400 }, { type: "done", stop_reason: "completed" }], () => clearActive(cid, m[1]));
    (state.messages[cid] ??= []).push({ id: m1, role: "assistant", text: "", reasoning: "Look at the files first.", tool_calls: [{ id: "tc" + m1, name: "list_dir", args: { path: "." }, result: "notes.md", is_error: false }], attachments: [], created_at: now(), model: "demo", usage: { input: 10, output: 5, cached: 0, cost: 0, duration_ms: 200 } },
      { id: m2, role: "assistant", text: "Sure — on it.", reasoning: "", tool_calls: [], attachments: [], created_at: now(), model: "demo", usage: { input: 10, output: 5, cached: 0, cost: 0.0001, duration_ms: 400 } });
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
