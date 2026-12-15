# Addendum — Closed Decisions (supersedes any "Open" item in the System Specification)

**Status:** Binding for the first implementation. If this addendum conflicts with the System Specification, this addendum wins.

## D1. Database — PostgreSQL only

- **PostgreSQL 16+** with the `pgvector` extension and built-in full-text search (`tsvector` + GIN). Run through `docker compose` (image with pgvector, e.g. `pgvector/pgvector`).
- SQLite is **dropped**: hybrid memory retrieval (D3), the job queue and the LangGraph checkpointer all need Postgres.
- Access via SQLAlchemy 2.x (async) + Alembic migrations. Repositories hide SQLAlchemy from the domain layer (storage abstraction requirement).
- Background jobs: a Postgres-backed queue (`SELECT ... FOR UPDATE SKIP LOCKED`) polled by an independent worker process. No Redis/Celery in the PoC.
- Credentials: separate table, encrypted at rest (Fernet or equivalent, key from environment variable, never in the DB).

## D2. LangGraph — used as the execution engine inside our own harness

LangGraph is a **component**, not the architecture. Target reference: the behavior of tools like Claude Code / ChatGPT agent (loop + harness + tools + memory + approvals).

- LangGraph owns: the agent loop as a graph (classify → retrieve → call model → tools → validate → persist), checkpoints (`langgraph-checkpoint-postgres`), interrupts for human approval, streaming of events.
- **Our harness owns** (written by us, wraps the graph): policies, tool permissions, budgets (iterations / time / tokens / cost), context assembly, model routing, tracing, cancellation, idempotency. Graph nodes call harness services; the harness never depends on graph internals.
- LangFlow is **not used** (it is a visual builder; the product spec lists a visual workflow builder as out of scope). Do not add it.
- Provider adapters sit behind our own interface; do not couple the domain to `langchain-*` model classes.

### D2.1 Model routing ("which model for which task")

Be explicit about what is knowable: the system cannot know the "best" model from first principles. It routes with **declared metadata + observed data**.

1. **Model catalog** (user-editable): per model → provider, context window, price per input/output/cached token, capabilities (tool calling, structured output, vision, streaming), a user-assigned **tier** (`light`, `default`, `complex`).
2. **Task roles** (from the product spec): default chat, complex reasoning, classification/extraction, summarization. Each role has a configured model.
3. **Auto-routing (optional, off by default):** a cheap classifier call (or rules first, model second) assigns the request a tier; the router picks the cheapest model in that tier that satisfies required capabilities and context size; falls back on provider failure.
4. **Observability:** every routing decision is stored with its reason (`routing_decision` in the execution trace) and shown in the activity timeline. The user can always override per message.
5. **Feedback loop (phase 2):** user thumbs / retries / failures per model+task-type feed back into routing. Do not claim learned routing in the PoC.

## D3. Memory retrieval — hybrid, two paths

Reference design (proven in the user's previous chatbot): **automatic retrieval + a search tool the LLM can call**.

**Storage.** Each memory / message chunk / conversation summary row has: `text`, `tsvector`, `embedding vector(N)`, `embedding_model` (id + dimensions), metadata (type, project_id, created_at, valid_until, source). Index: GIN on `tsvector`, HNSW on `embedding`.

**Path A — automatic (every turn, cheap).**
1. Embed the user message (one embedding call).
2. Run vector search and keyword/FTS search over memories + summaries in parallel, filtered by metadata (project, type, validity).
3. Fuse with **Reciprocal Rank Fusion** (k = 60), dedupe, apply the context budget, inject top results.
4. Skip Path A entirely for trivial messages (rule-based gate) to save tokens.

**Path B — tools exposed to the model (on demand).**
- `search_memory(query, mode = "keyword" | "semantic" | "hybrid", filters, limit)`
- `search_conversations(query, mode, date_range, limit)`
- `get_memory(id)`, plus write tools `save_memory` / `update_memory` / `invalidate_memory` (writes go through the validation + dedupe + conflict pipeline from the spec §6.1; sensitive writes may require approval).

**Embeddings.** External provider only, configurable (OpenAI-compatible `/embeddings` endpoint). Anthropic does not offer embeddings, so the embedding provider is independent from the chat provider. Because vectors from different models are **not comparable**, changing the embedding model must trigger a background **re-embedding job**; until it finishes, retrieval uses keyword search only for un-migrated rows.

**Extraction and consolidation.** Batched/deferred (e.g. after a conversation goes idle or every N messages) using the "extraction" model role, never a large model after every message. Rolling summaries per conversation, embedded and searchable.

**Optional later:** reranking with a cross-encoder / rerank API. Interface present, disabled by default.

## D4. Streaming transport — SSE for text, WebSocket for audio

- **SSE** for everything server → browser (model tokens, tool events, task status, activity timeline). One-directional, auto-reconnect, easy through Next.js Route Handlers.
- **WebSocket** only for **microphone audio** (browser → backend), because SSE cannot carry client → server streams.
- Next.js Route Handlers do not proxy WebSockets reliably. The BFF therefore mints a **short-lived signed ticket** (e.g. 60 s, single use) and the browser opens the audio WebSocket **directly to FastAPI** using it. Provider keys never reach the browser.
- Browser capture: `AudioWorklet` → 16 kHz mono PCM chunks.

## D5. Speech-to-text — external, provider-pluggable

- Interface `SpeechToTextProvider`: `open_stream(config) → async iterator of {partial | final | error}`; adapters isolated from the rest of the app.
- **Default adapter: Deepgram (streaming WebSocket).** Second adapter: AssemblyAI streaming. Third (optional): OpenAI realtime transcription. All external; nothing local.
- **Must verify before committing the default:** quality for **pt-BR** on the user's own voice/audio (vendor benchmarks are vendor-published and mostly English). Provider is a config value, so switching is a settings change, not a code change.
- Partial transcripts stream into the message input; final transcript replaces them. Audio is not persisted unless the user enables it.

## D6. MCP catalog — hybrid: curated seed + registry search

**Facts that shape this decision.** An official registry exists (`https://registry.modelcontextprotocol.io`, REST `GET /v0.1/servers`, cursor pagination) and its metadata is in `server.json` format. Its own documentation says it is **not intended to be consumed directly by host applications** (aggregators / sub-registries are the intended consumers) and that the API/data are still evolving. So: do not make the product depend on it at runtime.

**Design.**
1. **Curated seed catalog** committed to the repo (`catalog/seed.json`), versioned and reviewed by hand. This is what the UI shows by default. Each entry:
   `id, name, category, description, transport (stdio | streamable-http), launch (command/args or URL), auth (none | api_key | bearer | oauth), config_schema (JSON schema for required params), trust_level (curated | community | custom), verified (bool)`.
2. **Optional "Discover" tab**: server-side search against the official registry API (cached, rate-limited). Results are shown as **discoverable and untrusted**; connecting one goes through the normal approval flow. Registry data is parsed defensively (schema-validate, never execute anything on read).
3. **Custom server**: manual form (URL or command + env/headers).
4. States per spec §8.1: discoverable → configured → connected → disconnected. A catalog entry is never auto-trusted.

**Seed categories (resolve exact packages/URLs from the registry or each vendor's docs at build time; do NOT invent package names or URLs — set `verified: false` when not confirmed):**

| Category | Target integrations |
|---|---|
| Calendar / Email | Google Calendar, Gmail, Outlook / Microsoft 365 |
| Notes / Docs | Notion, Google Drive / Docs, Obsidian-style local vault |
| Dev | GitHub, GitLab, Linear, Sentry |
| Communication | Slack, Discord, Telegram |
| Web | Web fetch, Brave Search (or other search API), Playwright (browser automation) |
| Files / Data | Filesystem (sandboxed paths), PostgreSQL (read-only by default), SQLite |
| Productivity | Todoist / Tasks, Google Sheets |
| Memory / Time | Time & timezone utility |

**Realistic scope for the first build.**
- Must work: catalog UI, seed + custom servers, stdio and streamable-HTTP transports, API-key/bearer auth, tool discovery, per-tool enable/disable, approval gates, audit log.
- **OAuth flows** (Google Calendar/Gmail, etc.) need a registered OAuth client per provider. Implement the generic OAuth connection manager with token storage/refresh, but mark each OAuth entry as "requires your own client credentials" in the UI. Do not fake it.
- stdio servers run inside the backend container (include Node and `uv`); each runs as a separate subprocess with only its own env vars (credential isolation), timeouts and output-size limits.
- Tool exposure follows spec §5.3: the model sees a tool index first and loads full tool schemas only for relevant integrations (`find_tools(query)` meta-tool).

## Build order for the one-shot (acceptance gate per step)

Implement in this order; each step must run end-to-end before the next one starts, with at least one automated test:

1. Compose stack (Postgres+pgvector, FastAPI, worker, Next.js) boots; migrations apply.
2. Chat with streaming over SSE; one provider (OpenAI-compatible) → then Anthropic adapter; model switch keeps history.
3. Persistence: conversation survives restart.
4. Memory: extraction job, hybrid retrieval (Path A), `search_memory` tool, memory inspector UI.
5. Harness: budgets, limits, approval gate, traces, usage records, activity timeline.
6. MCP manager + catalog + tool execution.
7. Tasks, scheduler and triggers (one-time, cron, interval, manual), survive restart with the browser closed.
8. Audio WebSocket + STT adapter streaming into the input.
9. Auto-routing (optional toggle).

Anything not finished must be listed in a `STATUS.md` with what works, what is stubbed and what is untested. Do not report a feature as done without running it.


## D7 — Product / UX direction (supersedes earlier "code-agent" framing)
The reference experience is **OpenAI Dots** and **Anthropic Claude Duet** (proactive, always-on personal agents), reproduced from their *public descriptions*. Consequences: (1) one **main thread** + named **channels**; (2) **Home** and **Inbox** as primary surfaces — the agent initiates (morning brief, follow-ups, scheduled work) and the user answers decisions; (3) **autonomy rules set once** (allow / ask / never per category) replace per-conversation permission modes; unattended runs wait in the Inbox for approvals; (4) tasks and times are **timezone-aware**; (5) a global **Pause**; (6) the agent's workspace is visible ("its computer": files, progress). Landing page is deferred.

## D8 — Packaging
Single repo: `docs/`, `front/`, `back/`, root `docker-compose.yml` (db + back + front), a Dockerfile in each of `front/` and `back/`, `setup.sh` for secrets. Named volumes (SELinux-safe on Fedora/Podman). Published ports bound to 127.0.0.1.
