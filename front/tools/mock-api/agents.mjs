// Background agents for the mock API. "spawn agents" in a chat starts three; tests move them with POST /__mock/agents.
const hex = (n) => n.toString(16).padStart(32, "0");
export const AGENT_IDS = [hex(1), hex(2), hex(3), hex(4)];
const SPECS = [
  ["Research", "Find portfolio references", { name: "web_search", args: { query: "portfolio ideas" } }],
  ["Notion", "Collect my projects from Notion", { name: "mcp__notion__search_pages", args: {} }],
  ["Site", "Build the portfolio page", { name: "read_file", args: { path: "design.md" } }],
];

export const agentRow = (i, root, now, extra = {}) => ({
  id: AGENT_IDS[i], root_id: root, parent_id: root, depth: 1, title: SPECS[i]?.[0] ?? "Images", status: "running", shape: i,
  created_at: now(), finished_at: null, tool: SPECS[i]?.[2] ?? { name: "web_search", args: { query: "photos" } }, todos_done: i === 1 ? 2 : 0, todos_total: i === 1 ? 5 : 0,
  tokens: 900 + i * 100, needs_you: false, idle: false, told_at: null, asked_at: null, ...extra,
});

export function agentRoutes(state, { now }) {
  let initial; // the chats as seeded, taken on the first reset
  const find = (id) => state.agents.find((a) => a.id === id);
  return [
    ["GET", /^\/api\/agents$/, () => state.agents],
    ["GET", /^\/api\/agents\/([^/]+)$/, (m, _req, res) => {
      const a = find(m[1]);
      if (!a) { res.writeHead(404, { "content-type": "application/json" }); res.end("{}"); return "STREAM"; }
      return { ...a, goal: SPECS[a.shape]?.[1] ?? "Find photos for the hero", steps: [
        { id: "s1", kind: "tool", text: "", name: "web_search", args: { query: "projects" }, state: "ok" },
        { id: "s2", kind: "tool", text: "", name: "read_file", args: { path: "lgtm-bot.md" }, state: "ok" },
        { id: "s3", kind: "message", text: "only the 5 latest", name: null, args: {}, state: "ok" },
        ...(a.tool && a.status === "running" ? [{ id: "s4", kind: "tool", text: "", name: a.tool.name, args: a.tool.args, state: "run" }] : []),
      ] };
    }],
    ["POST", /^\/api\/agents\/([^/]+)\/stop$/, (m) => { const a = find(m[1]); if (a) Object.assign(a, { status: "cancelled", finished_at: now() }); return { ok: true }; }],
    // {items: [...]} replaces the list; {patch: {id: {...}}} changes some; {add: index, parent: id} adds one below another
    // test seeding: {cid, messages} fills a chat, {channels: n} adds channels
    ["POST", /^\/__mock\/seed$/, async (_m, req) => {
      let raw = ""; for await (const c of req) raw += c;
      const b = JSON.parse(raw || "{}");
      initial ??= structuredClone(state.messages);
      if (b.reset) state.messages[b.reset] = structuredClone(initial[b.reset]);
      if (b.messages) state.messages[b.cid] = b.messages;
      for (let i = 0; i < (b.channels ?? 0); i++) state.convs.push({ ...state.convs[0], id: "seed-" + i, title: "Channel " + i });
      return { ok: true, channels: state.convs.length };
    }],
    ["POST", /^\/__mock\/agents$/, async (_m, req) => {
      let raw = ""; for await (const c of req) raw += c;
      const b = JSON.parse(raw || "{}");
      if (b.items) state.agents = b.items;
      if (b.add !== undefined) { const p = find(b.parent); state.agents.push(agentRow(b.add, p.root_id, now, { parent_id: p.id, depth: p.depth + 1 })); }
      for (const [id, v] of Object.entries(b.patch ?? {})) Object.assign(find(id) ?? {}, v);
      return { agents: state.agents };
    }],
  ];
}

/** The orchestrator's turn: three spawn_agent calls, then one line. The agents appear as each call returns. */
export function spawnRun(state, { res, sse, cid, rid, now, clearActive }) {
  const mid = "g" + Date.now(), calls = SPECS.map(([title, task], i) => ({ id: "sp" + i + mid, name: "spawn_agent", args: { title, task } }));
  const text = "I split it into three agents. You can keep talking to me.";
  state.agents = [];
  res.on("close", () => clearActive(cid, rid));
  res.writeHead(200, { "content-type": "text/event-stream", "cache-control": "no-cache" });
  const w = (e) => res.writableEnded || res.write(`data: ${JSON.stringify(e)}\n\n`);
  const steps = [() => w({ type: "run_start", run_id: rid }), () => w({ type: "assistant_start", message_id: mid, model: "demo" }),
    ...calls.map((c) => () => w({ type: "tool_call", ...c })),
    ...calls.map((c, i) => () => { state.agents.push(agentRow(i, cid, now)); w({ type: "tool_result", id: c.id, result: AGENT_IDS[i], is_error: false, duration_ms: 20 }); }),
    () => w({ type: "assistant_start", message_id: mid + "b", model: "demo" }), () => w({ type: "text_delta", delta: text }),
    () => { (state.messages[cid] ??= []).push(
      { id: mid, role: "assistant", text: "", reasoning: "", tool_calls: calls.map((c, i) => ({ ...c, result: AGENT_IDS[i], is_error: false })), attachments: [], created_at: now(), model: "demo" },
      { id: mid + "b", role: "assistant", text, reasoning: "", tool_calls: [], attachments: [], created_at: now(), model: "demo" });
      w({ type: "done", stop_reason: "completed" }); clearActive(cid, rid); res.end(); }];
  const t = setInterval(() => { const f = steps.shift(); if (f) f(); else clearInterval(t); }, 220);
  return "STREAM";
}
