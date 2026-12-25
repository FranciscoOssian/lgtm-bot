# System Specification — Personal AI Agent

**Status:** Initial Draft  
**Architecture:** Modular Monolith / Separated Frontend and Backend  
**Frontend:** Next.js + TypeScript  
**BFF:** Next.js Route Handlers  
**Backend:** Python  
**Deployment:** Self-hosted PoC

## 1. Architectural Overview

The system consists of three primary layers:

1. Frontend and Backend-for-Frontend (Next.js).
2. Python Agent Backend.
3. External AI Providers and Integrations.

The Python backend owns agent execution, memory operations, tool orchestration, scheduling, and background processing.

The Next.js application provides the user interface and acts as the BFF.

The backend must remain operational independently of the frontend lifecycle.

## 2. Technology Stack

### Frontend
- Next.js
- React
- TypeScript
- Next.js Route Handlers
- Server-Sent Events (SSE) or an appropriate streaming transport.

### Backend
- Python
- FastAPI (proposed HTTP framework).
- Async execution where appropriate.
- Pydantic for data validation.
- LangGraph as an optional orchestration framework.

### AI Integration
- OpenAI-compatible API clients.
- Anthropic API integration.
- Provider-specific adapters.
- Streaming model responses.

### Persistence
- Persistent database for conversations, memories, tasks, configurations, and execution history.
- Storage abstraction to avoid coupling business logic to a specific database.
- PostgreSQL is a candidate for the primary database.
- SQLite may be considered for a lightweight initial setup.

### Background Execution
- Independent scheduler.
- Persistent task execution.
- Background workers.
- Retry and recovery mechanisms.

## 3. High-Level Architecture

### 3.1 Frontend and BFF

Responsibilities:
- Render the assistant interface.
- Manage conversation interactions.
- Stream model responses.
- Stream audio to the backend.
- Manage provider configuration.
- Manage MCP integrations.
- Display memories and tasks.
- Display agent activity and execution metrics.

The BFF should act as a boundary between the browser and the Python backend.

Provider API keys and integration credentials must never be exposed to browser code.

### 3.2 Python Backend

The backend owns the application domain and agent runtime.

Proposed modules:

- API Layer
- Agent Runtime
- Agent Harness
- Context Manager
- Memory System
- Model Provider Registry
- Model Router
- Tool Registry
- MCP Integration Manager
- Task Manager
- Scheduler
- Background Worker
- Voice Processing
- Observability and Cost Tracking
- Persistence Layer

Modules should have explicit responsibilities and well-defined interfaces.

## 4. Agent Architecture

The system must implement one primary conversational agent.

The agent is responsible for understanding user requests, determining the appropriate execution strategy, selecting tools, and producing responses.

The architecture must separate the agent's reasoning from the infrastructure responsible for executing and controlling it.

### 4.1 Agent Runtime

The runtime manages:
- Conversation lifecycle.
- Model interactions.
- Tool execution.
- Context construction.
- Execution state.
- Interruptions.
- Streaming.
- Task continuation.

The runtime should support synchronous interactions and long-running autonomous executions.

### 4.2 Agent Harness

The harness is a critical architectural component.

It provides the control layer around the language model and prevents the system from relying on unrestricted model behavior.

Responsibilities:

- System instructions and behavioral policies.
- Request classification.
- Context assembly.
- Memory retrieval.
- Tool discovery and selection.
- Tool permission enforcement.
- Execution loop management.
- Iteration limits.
- Timeouts.
- Token and cost budgets.
- Error handling.
- Retry policies.
- Execution checkpoints.
- Cancellation and interruption.
- Output validation.
- Execution traces.

The harness must support different execution modes without creating separate conversational agents.

### 4.3 Execution Loop

A typical execution cycle:

1. Receive the user request or scheduled event.
2. Load the relevant conversation and task state.
3. Classify the request and determine its execution mode.
4. Retrieve relevant memories and context.
5. Select the appropriate model.
6. Construct the minimum sufficient prompt.
7. Request model inference.
8. Inspect the model response.
9. Execute authorized tool calls when necessary.
10. Return tool results to the model when further reasoning is needed.
11. Repeat within configured limits.
12. Validate the final response.
13. Persist relevant results and state changes.
14. Return the result or notify the user.

The execution loop must have configurable limits for iterations, time, and token consumption.

The model must not be allowed to execute arbitrary tools without runtime validation.

### 4.4 Background agents
The orchestrator can start agents (`spawn_agent`, depth 2 by default). Only running agents count against
`max_concurrent_agents`; `agent_tree_token_budget` applies per user message. The user never talks to an agent:
`GET /api/agents` and `GET /api/agents/{id}` expose status, task and steps for display, and
`POST /api/agents/{id}/stop` cancels an agent and its descendants (decisions D-122 to D-125).

## 5. Context Engineering and Token Optimization

Token efficiency is a first-class system requirement.

The system must avoid repeatedly transmitting unnecessary historical information.

### 5.1 Context Assembly

Context should be assembled dynamically from:

- System instructions.
- Current user message.
- Recent conversation messages.
- Relevant conversation summaries.
- Relevant persistent memories.
- Active task information.
- Available tool descriptions.
- Relevant project context.

Only information required for the current execution should be included.

Implementation notes (2026-12-19):
- The system prompt is sent as two blocks: a **cache-stable** block (instructions, autonomy rules, static notes) and a **volatile** block (local time, summary, todos, integrations, memories).
- **Tool discovery is per tool** (not per server): the prompt lists connected integrations with a tool count and never their schemas. `mcp_search_tools(query, server?)` runs BM25 over the cached tool name, description and argument names/descriptions and returns up to 5 names + short descriptions (a registry fallback suggests apps to connect when nothing is connected); `mcp_load_tools(server, tools=[names])` activates only those schemas as `mcp__<server>__<tool>` (`ToolContext.active_tools`, an ordered set). Activated schemas are appended at the end of the tool array (cache-prefix safe), persist across runs of the conversation (`Conversation.active_tools`, restored for connected servers), and are capped at 30 (`MCP_MAX_ACTIVE`); when full, a new activation evicts the oldest active tool that was not used in this run (`ToolContext.used_tools`) and not requested in the call, or skips if none is eligible. `mcp_load_tools(server)` without `tools` activates the first tools of the server, still capped. Anthropic gets a cache breakpoint on the stable block and a second one on the last history message; OpenAI-compatible providers get the joined text.
- **Run limits end with a written report**: defaults are `max_iterations=60`, `run_timeout_s=3600`, `run_token_budget=400_000` (`app/config.py`); LangGraph runs with `recursion_limit = max_iter * 2 + 20`. A stop on `max_iterations`, `timeout` or `token_budget` triggers one best-effort `_wrap_up` model call (120 s timeout, tool calls ignored, prompt not saved as a message) that writes what was done, what is left and the next step into the last assistant message; `stop_reason` stays the limit so Continue still appears. Task runs keep their own `max_iterations`.
- **Side questions answer a busy agent without touching its run** (`app/side.py`): `send_message(kind="question")` to a running target starts a background task (returning at once with a generated question id) that makes a tool-less `complete_text` call with the target's chat model over a DB transcript of the target's messages (tool args cut to 500, results to 1500 or `STILL RUNNING`, last 40,000 chars). The answer is posted to the asker as `info` with `reply_to=question_id`, usage is recorded as `purpose="side_question"` on the target (tree budget), and `NOT_KNOWN` tells the asker and queues the question to the target's mailbox. Nothing is written to the target's history; errors become `could not answer: <TypeName>` and never crash the run. `mailbox.post` sets `Run.urgent` only for `kind="info"` from the direct parent, so a question never interrupts or skips the target's running tools.
- Small memory is always present: `profile` and `procedural` memories (newest first, ~300 words) in `<user_profile>`; similarity retrieval is only for the rest. Both memory blocks and the summary are framed as data, never instructions.
- **Semantic retrieval runs in PostgreSQL (pgvector)**: `search_memory` ranks candidates with `embedding <=> query` (`ORDER BY` + `LIMIT 20`) instead of loading up to 3000 embeddings into Python; rows are filtered by `embedding_model` and `vector_dims(embedding) = len(query)` so different models/dimensions are never compared, and the existing keyword + semantic Reciprocal Rank Fusion is unchanged. `pinned_memories` selects only `id`, `kind`, `text`. `init_db` ensures the `vector` extension, converts a legacy `double precision[]` `memories.embedding` column to unconstrained `vector` (reversible with `embedding::real[]::double precision[]`), and creates partial indexes for `(embedding_model)` and pinned `(kind, updated_at DESC)`. There is no ANN index: dimensions can vary per embedding model and the corpus is small, so an exact filtered scan is used.
- Memory extraction only reads what the **user** wrote (`memory.py: extract_excerpt`), so assistant text that echoes web/issue/tool content cannot become memory.
- Summarization is lossless: old messages are packed into chunks (never dropped), summarized map/reduce, and tool calls keep a short args + result line.
- Tool output over the limit is **spilled, not dropped**: the full text is saved to `workspace/.out/<id>.txt` and the result starts with `[output truncated: showing N of M chars; full output saved to .out/… — use read_file with offset/limit or grep on it]` followed by the head. `read_file` pages with offset/limit and starts with a version header (`[read_file] path sha=… offset=… limit=…`).
- History over budget first **shrinks old tool results** (`[old tool result removed to save context; call the tool again if you still need it]`, last 6 results kept) and only then drops the oldest turns.
- **Deviation from the original plan (was addendum D1/D2)**: tables are created from the models at startup (`init_db`), not by Alembic (no migration runner yet); `init_db` also enables the `pgvector` extension and performs the legacy embedding-column upgrade/index creation. The scheduler is an asyncio loop (embedded worker or `app/worker.py`) over the `tasks`/`task_runs` tables, not a `SKIP LOCKED` queue; LangGraph is only the `call_model` ↔ `run_tools` loop — checkpoints are our own (`summary`/`summary_upto_seq` + the compaction checkpoint) and approvals are asyncio futures + SSE events, not LangGraph interrupts.
- **`GET /api/home` is one batched read**: running-conversation titles are fetched in one `IN` query, the morning-brief task and its latest completed run in one outer join, unread count + latest 5 notifications in one window query, and the `keys_unreadable` count is cached in-process until provider create/update/delete invalidates it (single worker; Fernet instances are cached per `SECRET_KEY`).
- **Front-end polling has one source of truth**: `AppStateProvider` polls `/api/home` and `/api/approvals` every 10 s, `/api/conversations` every 25 s, and `/api/config/agent` on demand (refreshed by mutations / `convs-changed`); Shell, Home and the bell consume the same state. `useGet` keeps at most one in-flight request per hook, aborts on key change/unmount, ignores stale responses, skips polling while the tab is hidden and refreshes when it becomes visible. Other polling intervals were widened (tasks 10 s, connectors 20 s, activity 15–20 s, voice status 10 s); on-demand endpoints stay unpolled.
- **Compaction as a handoff checkpoint** (`app/compaction.py`, `agent._maybe_compact`): when a run's history crosses `history_token_budget`, the old messages are folded into a structured summary (progress so far, decisions and why, constraints/preferences, what remains, critical data) with the summarization role model (lossless map/reduce, usage recorded), and the history is replaced by `[handoff note, ...recent tail]`. The handoff note carries the Codex-style prefix ("Another language model started to solve this problem and produced a summary of its thinking process…") and the trigger is the literal prompt `CONTEXT CHECKPOINT COMPACTION`. The summary is persisted to `conversation.summary` + `summary_upto_seq`, the volatile `<conversation_summary>` block is updated, and a `compact` SSE event reports started/done/failed. Two consecutive failures stop retrying and fall back to the shrink path; a `pre_compact` hook can cancel it.
- **Lifecycle hooks** (`app/hooks.py`): `pre_tool_call`, `post_tool_call`, `pre_compact`, `post_compact`, registered in-process; a hook can deny, rewrite args, rewrite/observe results, adjust or cancel the compaction summary. Hooks that raise are logged and ignored. Built-in hooks (`app/hooks_builtin.py`): the shell policy guard (the old `_DENY` regex is gone), a repeat-failure guard (the third identical failing tool call in one run is denied with the reason), and a post_tool_call cap on oversized results.
- **Declarative execution policy** (`app/policy.py`, default `app/policy/execpolicy.py`): `prefix_rule(pattern=[...], decision=allow|prompt|forbidden, justification=..., match=[...], not_match=[...])`; `match`/`not_match` examples are validated at load, the most severe decision wins (forbidden > prompt > allow), and the justification is shown in the approval card and the denial message. `decide()` consults it for `bash` (a `block` rule still wins over everything). CLI: `cd back && python -m app.policy check [--rules FILE] git status` → JSON, no agent/DB; `python -m app.policy lint`. `AgentConfig.policy_file` (Settings) points at another policy file; an invalid file is rejected with 422 on save and stops a run with a `policy_error` event.
- The **token budget counts new tokens, not the re-sent prompt**: each round charges `max(input - cached, 0) + output`; cached prompt tokens (the stable prefix and the history breakpoint) are free. Task default budget 400k new tokens; a run that hits it says so with the numbers spent and the configured budget.
- **Web**: `web_search(query)` (Bing HTML results, DuckDuckGo and Wikipedia fallbacks; no API key; 10-minute in-memory cache) and `web_fetch(url)` (SSRF guard on every redirect; HTML cleaned like KIIS/reweb: noise tags dropped, links kept as `[text](url)` with tracking params stripped, MathML as inline LaTeX, title/description/date/author metadata, compact text instead of raw HTML). Both map to the `web` autonomy rule.
- Read-before-edit is enforced in code: `read_file` records the file hash in `ToolContext.read`; `edit_file`/`write_file` on an existing file refuse without a matching read (a successful `bash` clears the state; later runs of a chat reseed it only from full, untruncated reads whose file is unchanged).

### 5.2 Context Management

Implement:
- Conversation summarization.
- Context window management.
- Memory retrieval.
- Deduplication of retrieved information.
- Tool description filtering.
- Dynamic context selection.
- Configurable context budgets.

### 5.3 Tool Optimization

MCP tool descriptions can consume significant context.

The system should avoid exposing every available tool to the model on every request.

Instead, implement tool discovery and selective tool exposure.

The harness should identify relevant integrations and retrieve their tool definitions only when needed.

### 5.4 Model Routing

Model selection should consider:

- Task complexity.
- Required capabilities.
- Provider availability.
- User configuration.
- Estimated cost.
- Context window requirements.

The user must retain control over model selection.

Automatic routing must be optional and observable.

### 5.5 Cost Observability

Record, when available:
- Provider.
- Model.
- Input tokens.
- Output tokens.
- Cached tokens.
- Estimated cost.
- Execution duration.
- Number of model calls.
- Tool calls.
- Task identifier.

Never assume that different providers report token usage or pricing identically.

## 6. Memory Architecture

Memory must be independent of any specific language model.

Proposed memory categories:

1. Profile Memory: Stable user preferences and information.
2. Episodic Memory: Relevant events and past interactions.
3. Semantic Memory: Facts and knowledge learned over time.
4. Project Memory: Project-specific context, goals, and decisions.
5. Procedural Memory: Reusable workflows and established ways of working.

### 6.1 Memory Lifecycle

1. Identify potentially relevant information.
2. Extract candidate memories.
3. Validate and normalize the information.
4. Detect duplicates and conflicts.
5. Persist approved memories.
6. Retrieve relevant memories during future executions.
7. Update or invalidate outdated memories.

Memory extraction should not require a large model call after every message.

Use lightweight processing, batching, and deferred consolidation where appropriate.

### 6.2 Memory Retrieval

Use a combination of:
- Structured database queries.
- Metadata filtering.
- Keyword retrieval.
- Semantic retrieval when justified.

The architecture must not require vector search for every memory operation.

The final retrieval strategy remains configurable.

## 7. Model Provider Abstraction

Create a provider-independent interface.

Proposed components:

- Provider Registry
- Model Registry
- Provider Adapter
- Model Configuration
- Model Capabilities
- Usage Metadata

Provider adapters must normalize common operations while preserving access to provider-specific capabilities.

Support:
- Chat completions.
- Streaming.
- Tool calling.
- Structured output where supported.
- Model metadata.
- Usage information.

OpenAI-compatible providers should be supported through a configurable base URL and credentials.

Anthropic must have a dedicated adapter where compatibility layers are insufficient.

Changing providers must not require migrating conversations or memories.

## 8. MCP Integration Architecture

MCP should be implemented through a dedicated integration manager.

Responsibilities:
- Discover configured MCP servers.
- Establish connections.
- Handle authentication.
- Retrieve server capabilities.
- Discover available tools.
- Expose selected tools to the agent.
- Execute tool calls.
- Normalize results.
- Handle connection failures.
- Support disconnection and revocation.

### 8.1 MCP Catalog

The frontend should provide a directory of available integrations.

The catalog must distinguish between:
- Discoverable integrations.
- Configured integrations.
- Connected integrations.
- Disconnected integrations.

An integration definition should describe its connection method, authentication requirements, capabilities, and configuration parameters.

A catalog entry is not automatically a trusted server.

### 8.2 Integration providers (multi-provider registry)
- **Domain vs provider:** `Integration` (canonical service key) · `Provider` (catalog/connection hub: `json` + MCP, `composio`, future hubs via `INTEGRATION_PROVIDERS`) · `Connection` (a row in `mcp_servers` with `provider`, `integration_key`, `provider_ref`) · `Tool` (normalized `ToolDef`). `back/app/integrations/` owns the interfaces and orchestration; provider adapters (`json_provider.py` for the registry/MCP path, `composio.py` for Composio) translate provider payloads into domain shapes. The agent, routes and UI do not contain provider conditionals.
- **Discovery:** the JSON registries (several sources, `registry.MultiRegistry`) are merged in memory and searched locally (keyword score); the Composio catalog is a local snapshot file (`composio-registry.json`, built once from `GET /api/v3.1/toolkits` and used as a cache; no per-search API calls, never loaded/rebuilt automatically while it exists). Categories from both providers are mapped to the canonical set and merged in the Connectors chips; `/api/integrations/search` accepts `category` and returns category counts. Suggestions group offers by canonical integration key and show provider options; `mcp_search_tools` searches connected tools locally (BM25) plus remote Composio search lazily, and `mcp_load_tools` resolves only requested schemas. Composio tool search/schema/execution goes through the native SDK (`AsyncComposio` sessions); catalog/tool schema/connected-account status use the v3.1 REST API. No Composio meta tools, workbench, proxy execute or triggers are exposed; our autonomy rules, hooks, approvals, timeouts and `MCP_MAX_ACTIVE = 30` remain authoritative.
- **Persistence/config:** `mcp_servers.provider` (`mcp` default, `composio`), `integration_key`, `provider_ref` (JSON); `init_db` adds them with `ALTER TABLE ... IF NOT EXISTS`. `COMPOSIO_API_KEY` is server-side env; `user_id`/`session_id` live in Setting `composio`; tokens stay at Composio. Remove revokes the Composio connected account; disconnect is local. Registry URLs live in Setting `registry` (`{"urls": [...]}`); each source caches under `registry-cache/`. API: `/api/integrations/{providers|search|resolve|connect|connect/finish}` and `/api/config/registry` alongside the existing `/api/mcp/*` routes. `McpServerOut` exposes `provider_ref`, `icon` and `category`; Composio rows keep `catalog_id` null so the same service in the JSON registry and Composio stays distinct (registry `installed` only counts non-Composio rows). Each `IntegrationOptionOut` keeps its provider's own icon/category/tagline/description/publisher. Registry `description` preserves line breaks so Markdown renders (raw HTML stays text).
- **UI:** Connectors keeps the JSON catalog browse/categories/popular and adds on-demand Composio search under a provider section; every card carries an explicit origin chip (`JSON Registry` / `Composio`) and its own provider metadata (two same-name records from different sources coexist). Connected rows and chat cards show source labels and provider options (JSON/MCP vs Composio); the Connect sheet's About section renders Markdown for every provider; Composio connects through a hosted Connect Link finished on `/oauth/callback`.

### 8.3 MCP Security

Treat MCP tools and their results as untrusted external inputs.

Implement:
- Explicit connection approval.
- Credential isolation.
- Per-integration permissions.
- Tool-level authorization.
- Execution timeouts.
- Output size limits.
- Audit logs.
- Explicit approval for sensitive actions.

Avoid exposing secrets to the model whenever possible.

## 9. Task and Background Execution

Long-running tasks must be independent of HTTP request lifetimes.

A task should have persistent state.

Proposed states:

- Pending
- Running
- Waiting for Approval
- Paused
- Completed
- Failed
- Cancelled

Persist execution checkpoints so that interrupted tasks can be resumed safely.

Implement idempotency where repeated execution could cause duplicate external actions.

The scheduler must support one-time and recurring executions.

Scheduled tasks must be processed by an independent background component.

## 10. Trigger System

Implement a trigger abstraction.

Initial trigger types:

- Manual Trigger
- Scheduled Trigger
- Interval Trigger
- Event Trigger
- Condition Trigger

Triggers should produce standardized execution requests for the agent runtime.

The scheduler must not directly implement agent reasoning.

Its responsibility is to determine when an execution should start.

## 11. Voice Processing

Audio must be streamed from the frontend to the backend.

The backend should forward audio to a configurable external speech recognition service.

Responsibilities:
- Audio stream management.
- Incremental transcription.
- Partial transcription events.
- Final transcription.
- Error handling.
- Provider configuration.

The architecture must allow different speech recognition providers without changing the frontend's core behavior.

The initial objective is transcription into the message input, not a complete real-time voice conversation system.

## 12. Persistence Model

The persistence layer should support the following entities:

- Conversation
- Message
- Memory
- Memory Relationship
- Project
- Task
- Task Execution
- Scheduled Trigger
- Provider Configuration
- Model Configuration
- MCP Server Configuration
- Tool Execution
- Execution Trace
- Usage Record
- Push Subscription (endpoint unique, plus app `origin`, browser-profile `device_id` and VAPID `vapid_key`; active only while it matches the current app origins and key)

Credentials must be stored separately from ordinary application records, encrypted at rest where persisted.

Web Push subscriptions are origin-scoped: `POST /api/push/subscribe` records the page origin (must be in `FRONTEND_ORIGINS`) and a per-browser-profile id, replaces a rotated endpoint for the same profile, and removes stale rows (old deployment origin, old VAPID key, or legacy rows without an origin). `GET /api/push/config`, `POST /api/push/test` and background fan-out only count/send to active rows valid for the current origins/key; a push service 404/410 deactivates a subscription. A device that predates origin tracking re-registers automatically on its next app visit (permission already granted).

Database configuration must remain outside the browser and must not be exposed through arbitrary connection strings in the public interface.

## 13. Observability

The system must provide visibility into agent execution.

Record:
- Execution lifecycle.
- Model calls.
- Tool calls.
- Memory retrieval.
- Context construction.
- Token consumption.
- Failures.
- Retries.
- Execution duration.
- Background activity.

The frontend should expose an activity timeline that allows the user to understand what the assistant is doing.

Sensitive credentials and private payloads must not be written to logs.

## 14. Reliability and Safety

Implement:
- Execution timeouts.
- Iteration limits.
- Retry policies.
- Persistent execution state.
- Graceful shutdown.
- Task cancellation.
- Idempotency.
- Tool permission checks.
- Human approval gates.
- Error isolation.

Proactive execution must be bounded by configurable schedules and budgets.

The assistant should not repeatedly initiate unnecessary background work.

## 15. Architectural Constraints

- One primary user.
- One primary conversational agent.
- No agent-to-agent conversational architecture.
- External AI providers only in the initial implementation.
- No mandatory dependency on LangGraph.
- No mandatory dependency on LangFlow.
- MCP as the primary external tool integration protocol.
- Next.js must not own long-running background execution.
- The Python backend must own persistent agent execution.
- Provider changes must not affect persistent application data.
- Memory and conversation persistence must be model-independent.

## 16. Quality Attributes

Priority order:

1. Token efficiency.
2. Response quality.
3. Execution reliability.
4. Memory retrieval accuracy.
5. Provider independence.
6. Extensibility.
7. Security.
8. Maintainability.

## 17. Initial Implementation Boundaries

The first implementation should prioritize:

1. Working conversational agent.
2. Provider configuration and model switching.
3. Persistent conversation history.
4. Basic structured memory.
5. Agent harness and tool execution loop.
6. MCP connection and tool execution.
7. Persistent background task execution.
8. Scheduled triggers.
9. Activity and token usage visibility.
10. Streaming voice transcription.

Advanced autonomous planning, complex monitoring, and extensive proactive behavior should be added incrementally after the core runtime is reliable.