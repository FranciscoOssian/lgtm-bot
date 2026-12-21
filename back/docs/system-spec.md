# Backend — System Spec (as built)

Whole-system spec: `/docs/system-spec.md` (current state); decisions: `/docs/decisions.md`; gaps: `/docs/gaps.md`.

## Stack
Python 3.12 · FastAPI · async SQLAlchemy 2 + asyncpg · PostgreSQL · LangGraph (state machine inside our own harness) · httpx · MCP Python SDK (1.x and 2.x APIs supported) · croniter + zoneinfo · cryptography (Fernet).

## Modules (`app/`)
`config` env settings · `db`/`models` tables (settings, providers, models, conversations, messages, memories, tasks, task_runs, mcp_servers, events, usage, notifications) · `security` API key, Fernet, WS tickets · `providers` OpenAI-compatible + Anthropic adapters (neutral message format, retries) · `core` shared helpers (rules, pause, main thread, routing, usage) · `agent` harness · `memory` · `scheduler`/`worker` · `stt` · `routes/{chat,settings,data,files}` · `tools/{base,builtin,mcp_client,catalog.json}`.

## Harness (`agent.py`)
LangGraph graph `call_model → run_tools → …` with our own: iteration/time/token limits, cancellation, tracing events, context assembly (system prompt with user-local time and autonomy rules + retrieved memories + trimmed history with rolling summary). Runs are background asyncio tasks (`RunManager`); clients observe a replayable SSE stream (`/api/runs/{id}/stream?from=N`).

**Autonomy:** `category(tool)` maps a tool to one of 7 categories; `decide(tool, rules, session_allowed)` → `allow | ask | deny`. Per-MCP-tool policy overrides; `block` hides the tool. **Ask** → `approval_request` event + future; interactive waits 10 min, unattended waits 24 h and is listed in `PENDING` (`GET /api/approvals`).
**Tools:** read_file, write_file, edit_file, list_dir, grep, bash, web_fetch, todo_write, ask_user, follow_up, schedule_task, search_memory, save_memory, update_memory, invalidate_memory, search_conversations, notify_user, mcp_load_tools; MCP tools lazy-loaded as `mcp__{server}__{tool}`.

## API (all under `/api`, header `X-API-Key`)
conversations CRUD · `GET /main` · `POST /conversations/{id}/messages` · `/regenerate` · `/runs/{id}/{stream,cancel}` · `/runs/{id}/approvals/{call}` · `/runs/{id}/answers/{call}` · `GET /approvals` · `GET /home` · `POST /brief` · tasks CRUD + run/runs · `/hooks/{task}?token=` (no key, per-task token) · memories · mcp catalog/servers/connect/discover · providers/models/presets/test · `/config/{roles,routing,stt,rules,agent}` · `/files`, `/files/content`, `/files/download` · usage, events, notifications · `POST /stt/ticket` + `WS /ws/stt?ticket=`.

## Security
API key (constant-time) · Fernet-encrypted secrets, masked on read · WS: Origin allow-list + single-use 60 s ticket · workspace path confinement (symlink-safe) · SSRF guard on `web_fetch` · bash approval-gated (**not a sandbox**; minimal env, deny-list, time/output caps) · refuses to start with default secrets · tool/web/file content treated as untrusted data in the system prompt.

## Known deviations
Embeddings stored as pgvector vectors (requires the `pgvector` extension; `init_db` migrates legacy float arrays) · OAuth for connectors not implemented (token/env based) · see `/docs/gaps.md`.
