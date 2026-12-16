// Realistic demo data for README screenshots and the promo video (MOCK_PRETTY=1). The smoke test never uses this.
export default function pretty(state, { now, MAIN, CH }) {
  const ago = (min) => new Date(Date.now() - min * 60e3).toISOString();
  const ahead = (min) => new Date(Date.now() + min * 60e3).toISOString();
  state.models.splice(0, state.models.length,
    { ...state.models[0], id: "mod1", model_id: "deepseek-chat", label: "deepseek-chat", price_in: 0.27, price_out: 1.1, price_cached: 0.07 },
    { ...state.models[0], id: "mod2", model_id: "deepseek-reasoner", label: "deepseek-reasoner", tier: "reasoning", price_in: 0.55, price_out: 2.19, price_cached: 0.14 });
  state.providers.splice(0, state.providers.length, { id: "p1", name: "DeepSeek", kind: "openai", base_url: "https://api.deepseek.com", key_hint: "…9f2a", enabled: true });
  state.convs.splice(0, state.convs.length,
    { id: CH, kind: "channel", title: "C# job hunt", pinned: false, model_config_id: null, updated_at: now(), todos: [] },
    { id: "ch-2", kind: "channel", title: "Portfolio site", pinned: false, model_config_id: null, updated_at: ago(90), todos: [] },
    { id: "ch-3", kind: "channel", title: "Learning C# async", pinned: false, model_config_id: null, updated_at: ago(600), todos: [] });
  const tc = (id, name, args, result) => ({ id, name, args, result, is_error: false, duration_ms: 300 });
  state.messages[CH] = [
    { id: "u1", role: "user", text: "Find remote C# back-end roles posted this week. Skip anything I've already seen.", reasoning: "", tool_calls: [], attachments: [], created_at: ago(20) },
    { id: "a1", role: "assistant", text: "", reasoning: "Check the seen list first, then search.", tool_calls: [tc("c1", "read_file", { path: "jobs/seen.md" }, "12 links"), tc("c2", "search_memory", { query: "C# experience level" }, "2 memories")], attachments: [], created_at: ago(19), model: "deepseek-chat", usage: { input: 4100, output: 90, cached: 3800, cost: 0.0004, duration_ms: 900 } },
    { id: "a2", role: "assistant", text: "", reasoning: "", tool_calls: [tc("c3", "web_fetch", { url: "https://remoteok.com/remote-c-sharp-jobs" }, "38 postings"), tc("c4", "web_fetch", { url: "https://weworkremotely.com/remote-dotnet-jobs" }, "17 postings")], attachments: [], created_at: ago(19), model: "deepseek-chat", usage: { input: 9200, output: 120, cached: 4000, cost: 0.0011, duration_ms: 1600 } },
    { id: "a3", role: "assistant", text: "Three new ones worth your time:\n\n1. **Northwind Labs** — Back-end Engineer (.NET 8), mid-level · fully remote, accepts Brazil\n2. **Fable Health** — C# API Developer, mid/senior · remote LATAM\n3. **Kestrel Pay** — Software Engineer, Payments (C#, PostgreSQL) · remote, USD contract\n\nSkipped 9 you'd already seen and 4 that were C# “nice to have”. Saved the new links to `jobs/seen.md`.", reasoning: "", tool_calls: [tc("c5", "write_file", { path: "jobs/seen.md" }, "ok")], attachments: [], created_at: ago(18), model: "deepseek-chat", usage: { input: 11800, output: 210, cached: 9000, cost: 0.0016, duration_ms: 2100 } },
    { id: "u2", role: "user", text: "Nice. Do this every weekday morning.", reasoning: "", tool_calls: [], attachments: [], created_at: ago(17) },
    { id: "a4", role: "assistant", text: "Done — **C# job hunt** runs weekdays at 08:00 and posts here. Anything new shows up as a short list like this one.", reasoning: "", tool_calls: [tc("c6", "schedule_task", { title: "C# job hunt", cron: "0 8 * * 1-5" }, "scheduled")], attachments: [], created_at: ago(17), model: "deepseek-chat", usage: { input: 12400, output: 60, cached: 11000, cost: 0.0009, duration_ms: 700 } },
  ];
  const T = (id, title, cron, next, status = "completed") => ({ id, title, prompt: title, trigger_type: "cron", cron, interval_seconds: null, run_at: null, next_run_at: ahead(next), timezone: "America/Fortaleza", deliver: "main", enabled: true, status, max_iterations: 15, token_budget: 150000, model_config_id: null, failures: 0, last_run_at: ago(60), created_at: ago(5000), webhook_path: null });
  state.tasks.splice(0, state.tasks.length, T("tk1", "C# job hunt", "0 8 * * 1-5", 18 * 60), T("tk2", "Morning brief", "30 8 * * 1-5", 18 * 60 + 30), T("tk3", "Weekly review", "0 17 * * 5", 3 * 24 * 60), T("tk4", "Portfolio uptime check", "0 */6 * * *", 140));
  const R = (s) => s.map((x, i) => ({ id: "r" + i + Math.random(), status: x, output: "3 new roles found.", error: x === "failed" ? "Provider timed out" : null, conversation_id: CH, usage: {}, started_at: ago((s.length - i) * 1440), finished_at: now() }));
  state.runs2 = { tk1: R(["completed", "completed", "completed", "failed", "completed", "completed", "completed"]), tk2: R(["completed", "completed", "completed", "completed", "completed"]), tk3: R(["completed", "completed"]), tk4: R(["completed", "completed", "completed", "completed"]) };
  state.memories = [
    { id: "m1", kind: "profile", text: "Back-end developer learning C#; prefers remote roles that accept candidates in Brazil.", source: "chat", created_at: ago(3000), embedded: true, invalidated: false, project: null, score: null },
    { id: "m2", kind: "procedural", text: "Wants short answers: the result first, details only if asked.", source: "user", created_at: ago(2000), embedded: true, invalidated: false, project: null, score: null },
    { id: "m3", kind: "project", text: "Building lgtm-bot: Python back end, Next.js front end, open model providers.", source: "chat", created_at: ago(900), embedded: true, invalidated: false, project: null, score: null },
    { id: "m4", kind: "semantic", text: "Gym every day 19:00–20:30, don't schedule anything then.", source: "chat", created_at: ago(400), embedded: true, invalidated: false, project: null, score: null },
    { id: "m5", kind: "episodic", text: "Applied to Northwind Labs on Dec 16.", source: "chat", created_at: ago(30), embedded: false, invalidated: false, project: null, score: null },
  ];
  state.mcp.splice(0, state.mcp.length,
    { id: "m0", slug: "fetch", name: "Web Fetch", description: "", transport: "stdio", command: "uvx", args: ["mcp-server-fetch"], url: null, env_keys: [], enabled: true, status: "connected", last_error: null, tools: [{ name: "fetch", description: "Fetch a URL", readonly: true }], tool_policy: {}, catalog_id: "fetch" },
    { id: "m2", slug: "github", name: "GitHub", description: "", transport: "http", command: null, args: [], url: "https://api.example/mcp", env_keys: ["GITHUB_TOKEN"], enabled: true, status: "connected", last_error: null, tools: [{ name: "list_issues", description: "", readonly: true }, { name: "create_issue", description: "", readonly: false }], tool_policy: {}, catalog_id: "github" });
  state.brief = true;
  state.draftTask = { title: "Weekly review", cron: "0 17 * * 5", reply: "Done: **Weekly review** runs every Friday at 17:00 and posts a short recap in your main chat." };
  const days = [...Array(7)].map((_, i) => new Date(Date.now() - (6 - i) * 864e5).toISOString().slice(0, 10));
  state.usage = { by_day: days.map((day, i) => ({ day, tokens: [18, 42, 31, 55, 48, 72, 64][i] * 1000, cost: [18, 42, 31, 55, 48, 72, 64][i] * 0.0004 })),
    by_model: [{ provider: "DeepSeek", model: "deepseek-chat", purpose: "chat", calls: 214, input: 251000, output: 38000, cached: 190000, avg_ms: 1400, cost: 0.11 },
      { provider: "DeepSeek", model: "deepseek-reasoner", purpose: "reasoning", calls: 9, input: 34000, output: 7000, cached: 0, avg_ms: 5200, cost: 0.034 }], recent: [] };
  const ev = (id, type, min, payload) => ({ id, type, scope_type: "conversation", scope_id: CH, ts: ago(min), payload });
  state.events = [ev(1, "run_end", 18, { stop: "completed", input: 12400, output: 60 }), ev(2, "run_end", 300, { stop: "completed", input: 9800, output: 210 }), ev(3, "tool_call", 19, { tool: "web_fetch" }),
    ev(4, "tool_call", 19, { tool: "read_file" }), ev(5, "tool_call", 18, { tool: "write_file" }), ev(6, "approval", 3, { tool: "bash" }), ev(7, "memory_extraction", 17, {}), ev(8, "memory_retrieval", 19, { count: 2 }), ev(9, "run_end", 1440, { stop: "completed", input: 8800, output: 150 })];
  state.approvals = [{ id: "t9", run_id: "r9", conversation_id: "ch-2", name: "bash", args: "npm run build && npx vercel --prod", title: "Portfolio site", ts: Date.now() / 1000, unattended: false, where: "/c/ch-2" }];
  state.prettyHome = () => ({ paused: false, main_id: MAIN, pending_approvals: 1, unread: 2, running: [{ run_id: "r-live", conversation_id: "ch-2", title: "Portfolio site", headless: false }],
    brief: { enabled: true, latest: { at: ago(300), text: "**3 new C# roles** overnight · **1 approval** waiting (portfolio deploy) · gym at 19:00, nothing scheduled then." } },
    upcoming: [{ id: "tk4", title: "Portfolio uptime check", next_run_at: ahead(140) }, { id: "tk1", title: "C# job hunt", next_run_at: ahead(18 * 60) }, { id: "tk2", title: "Morning brief", next_run_at: ahead(18 * 60 + 30) }],
    updates: [{ id: "n1", title: "C# job hunt", body: "3 new roles found.", ts: ago(300), read: false, link: "/c/" + CH }, { id: "n2", title: "Portfolio uptime check", body: "All green.", ts: ago(120), read: false, link: "/c/ch-2" }] });
}
