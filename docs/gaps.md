# Gaps — what is verified and what is not

The live answer to "what can I trust today?". It replaces the old root `STATUS.md`, which was a chronological log
(dated entries, superseded statements). History and *why* live in `docs/decisions.md` and `git log`; this file only
keeps what is true **now**. Update it when a gap closes or a new one appears.

## Verified (what the gates cover)
- **Back-end unit tests** (`cd back && pytest tests`): the harness rules (autonomy `decide()`, `run_tools()` verdicts,
  loop limits), memory/summaries, hooks, execution policy (DSL + CLI), per-tool MCP discovery, push fan-out/encryption,
  registry, web search, tools. No DB, no network.
- **Contract** (`back/tests/test_contract.py`): the OpenAPI snapshot is current, every operation is typed and
  secured, the SSE `RunEvent` union is documented.
- **Back-end e2e** (`back/tests/e2e.py` against a real PostgreSQL 16 + `back/tests/fake_provider.py`): API key
  enforcement, streaming + usage, approval allow/deny, autonomy rules, `allow_session` not unlocking `exec`,
  execution policy denial, repeat-failure hook, path traversal, memory, `ask_user`, workspace files, `follow_up`,
  regenerate, unattended approval → main thread, morning brief/timezone/pause, scheduler, tool discovery search.
  Needs the app with `EMBEDDED_WORKER=true` (the scheduler test relies on it).
- **Startup** (`back/tests/test_startup.py` with `DATABASE_URL` set): the real app lifespan.
- **Front-end**: `tsc`, `next build`, and `npm run verify` (mock API + production server + Playwright/Chrome at
  desktop and 390×844, light and dark): no console errors, no horizontal overflow, tab bar/drawer/sheet behaviors,
  composer, streamed reply, tap targets, manifest/icons/service worker, key flows (bell, tasks, memory, voice sheet,
  connectors including same-name sources, Markdown About and provider icons, theme Light/Dark/System incl. live
  device change, calls, push toggle states). The smoke test runs against the **mock API**, not the real backend.
- **Layers/lint**: `ruff`, `import-linter` (routes are a leaf), `scripts/quality.sh full` runs all of the above.
- **Docker**: images build (`docker compose build`) and the backend runs in the container; deploy script dry-runs
  with a fake `gcloud`/`docker`.
- Earlier, same engine: MCP stdio client against a local MCP server; Kokoro TTS measured in Portuguese (~14 s first
  sentence, then ~1.3 s).

## Not verified (gaps)
- **Real model providers** (DeepSeek/OpenAI/Anthropic) — only the fake provider was exercised in tests. This includes
  the **summarization model** (compaction), **embeddings/semantic memory**, and real **prompt-cache** behavior with
  appended tool schemas (order is append-only by construction, no live cache-hit measurement).
- **A real MCP server end-to-end** through `mcp_search_tools` / `mcp_load_tools` (tests use a fake `tools_cache`);
  MCP over HTTP; every connector registry entry (`verified:false`); the real MCP Registry (only unit-tested against a
  fake server).
- **Composio against the real service**: unit-tested against a fake HTTP server and fake `AsyncComposio` session; live
  verification with the owner's key/account covered catalog search (`/api/v3.1/toolkits`), session `search` for Figma
  tools, schema loading (`/api/v3.1/tools/{slug}`, including object `toolkit` payloads) and execution of
  `FIGMA_GET_FILE_METADATA` on a real file. Not yet verified live: Connect Link redirect/callback through the real
  Composio hosted page, connected-account deletion/revocation, rate-limit handling (429/7800), and execution of
  write/variable tools. The catalog snapshot was generated live (2,591 toolkits, 22 canonical categories, 1.4 MB) and
  local search/categories were exercised; the snapshot file is a cache (missing → built once from the API, then reused;
  never rebuilt automatically). Multi-registry merging and the new Registries sheet are covered by unit tests and the
  mock-API smoke test; real multiple remote registry URLs were not fetched in this environment. The UI smoke test
  covers the Composio flow only against the mock API. The Figma toolkit
  (Figma REST API) exposes read/render/design-token/variable/dev-resource tools; it has no generic tool to edit node
  fills or text, so arbitrary component edits cannot be done through this connector.
- **Push to a real device** (FCM/Apple): delivery, iOS Safari installed-PWA behavior, and a phone re-registering
  after the per-device toggle fix. The push routes were exercised live against Postgres with a fake push service.
  Origin/VAPID scoping, rotated-endpoint replacement and stale-row cleanup are covered by unit tests and the mock-API
  smoke test only; the real browser subscription flow after an origin change was not exercised here.
- **Browser push round-trip / service worker in a real browser**: only the mock-API smoke test and API-level tests.
- **Voice with real hardware**: a real microphone, echo/barge-in with speakers, real cloud voices (OpenAI, ElevenLabs,
  Deepgram Aura), yes/no keywords with real speech, call latency on the owner's machine, the call on a phone.
- **Whisper**: real model download, speed, silence threshold (`VOICED_RMS`) with a real microphone; Web Speech on
  iOS/Android; the dictation text display with real speech.
- **Docker/Podman full deploy on a real VM** via `gcloud compute ssh/scp` (the deploy script was dry-run with fakes;
  the real SSH run was the owner's, not part of the test suite). GitHub Actions/registry were removed.
- **Policy DSL against adversarial shell quoting**: prefix rules and the `bash -c "..."` hook are covered;
  `sh -c "…"`/`eval`/`xargs` are not.
- **PWA install on a real phone**; `npm run api:pull` (written, not exercised).
- **Not built (known open items from the original plan)**: `get_memory(id)` tool, routing feedback loop (thumbs/retries),
  OAuth flow against a real provider (the manager exists, no live run), classifier-based auto-routing (rule-based only),
  real-voice STT quality check for pt-BR, real MCP registry call.
- **pgvector semantic retrieval**: SQL (cosine ranking, model + dimension filters, hybrid RRF) was exercised against the
  configured external PostgreSQL in rolled-back transactions (pgvector 0.8.7, `embedding` already `vector`); real
  embedding generation was not exercised (no embedding role configured; fake provider has no `/embeddings`). The
  legacy `double precision[]` → `vector` conversion and index creation in `init_db` have not run against a legacy DB yet.
- **Performance measurements on the 2 vCPU / 1 GB VPS**: not measured here. The front-end request reductions and
  `/api/home` query consolidation are implemented, but CPU/RAM/swap/OOM numbers under load still need collection.
- **Motion quality**: the smoke test only checks that nothing breaks; judge it by using the app.
- **`back/tests/test_registry.py::test_download_saves_copy_and_failure_keeps_list`** fails in this environment
  (pre-existing env failure; deselected by `scripts/quality.sh`).
- **Phase 0 limits/tool persistence**: wrap-up reports, `_execute` active-tool saving and `start_run` restoration are
  covered by unit tests with a fake session/provider. The `conversations.active_tools` `ALTER TABLE` was not run
  against a real PostgreSQL database here, and the wrap-up report was not exercised with a real model provider.
- **Phase 2 subagents**: `back/tests/test_agents.py` covers context isolation, spawn limits and preload, reports,
  lifecycle/startup and child approvals against a real PostgreSQL with a fake provider; not verified with a real
  model provider. A woken orchestrator runs interactive (`headless=False`), so an approval with nobody there expires
  after 600 s. The child approval card in chat is covered by the mock-API browser smoke test only (desktop + mobile).
- **Phase 3 parent/child messages and interruption**: `back/tests/test_messaging.py` and `back/tests/test_interrupt.py`
  cover allowed pairs, waking a finished child with its history, the shared pair ping-pong limit (10 messages, reset by
  a non-messaging tool call in either conversation), urgent abort/redo (max 3 per run), read-tool cancellation,
  approval withdrawal and urgent delivery from parent/child/user against a real PostgreSQL with a fake provider; not
  verified with a real model provider. Only `info` from the direct parent sets urgent (questions never interrupt or
  skip anything; user messages do not set urgent — owner decisions); `ask_user` waits are not withdrawn by urgent.
- **Phase 4 side questions**: `back/tests/test_side.py` covers a question answered while the target is running a slow
  read tool (transcript shows `STILL RUNNING`, target history and run unchanged, answer posted as `info` with
  `reply_to`), the `NOT_KNOWN` path queueing the question to the target's mailbox, the error path, usage recorded as
  `side_question` on the target (counts in the tree budget), transcript cuts/40k limit, and a parent question
  arriving while a child has a running read tool plus pending calls (nothing interrupted or skipped). Not verified
  with a real model provider; no front-end UI change (side answers arrive as agent messages).
- **Subagent report after `start_run` failure**: if `start_run` raises after `mailbox.post` in `_finish_agent`
  (e.g. no model configured), the child report stays pending with no run started until a later run delivers it.
- **Run timing diagnostics**: stored messages/events/usage expose model-call `duration_ms`, tool `duration_ms`
  (which includes any approval wait) and compaction summary usage, but approval-request timestamps are not persisted
  as events, embedding usage has no `conversation_id`, and provider retries / time-to-first-token are not logged, so
  a slow run can be narrowed to a call but not fully attributed from stored data alone.

- **Agent drawer (phase 5)**: covered by back-end tests, the browser smoke (mock API) and one manual run of the real
  back-end with a scripted fake model. Not verified: a real model provider, a physical phone, two levels of agents
  end to end. The client polls `GET /api/agents` (1.5 s with agents on screen, 5 s otherwise); there is no push stream.

- **Mobile chat page scrolling**: fixed by locking the page height (`html,body` do not scroll). Checked in the
  browser smoke and confirmed on a physical phone.

## Backlog (ideas, not decided)

- **Plan ring stays amber**: a finished plan keeps the "Progress and files" ring filled. The owner wants a completed
  plan to go away after a while.
- **Main chat context**: it is permanent and deserves its own compaction policy (today it uses the same
  checkpoint as any channel). The API also sends every message on each load; the client only limits what it renders.
Ideas raised but not decided or scheduled: migrate the remaining legacy-CSS screens/forms to Tailwind + shadcn
primitives (Button, Input, Select, Dialog replacing `confirm()`, Tabs); per-agent shape choice; richer motion for
task completion; i18n (pt-BR); landing page; login for multi-user/remote exposure; classify
community registry servers into the store's categories with a small "decision" model (Laya / a new model role).

- **Chat UI — reply hidden in the steps trail**: sending a message during a run works and the agent replies, but the
  reply can end up hidden inside the collapsed steps trail. Cause: `front/src/components/Turn.tsx` shows only the last
  round's text as the answer; text from earlier rounds (for example a reply followed by more tool calls) is folded as
  a step. Idea, not yet approved: when a turn has tool calls or several rounds, keep the first round's text visible
  above the trail.
- **Voice call calibration**: the microphone picked up part of the agent's own speech, and the conversation flow does
  not feel natural yet. Needs calibration later.

## Known limits / deviations (by design)
- Dots/Duet are reproduced from **public descriptions**, not the products; `AgentDots` is an original implementation.
- No OAuth for connectors (tokens/env supplied by the user). The morning brief is only as useful as the apps connected.
- Composio is optional and requires internet/account; without `COMPOSIO_API_KEY` the provider reports `disabled` and the JSON/MCP flow is unchanged. Composio triggers, workbench, proxy execute and meta tools are intentionally out of scope; the project's own autonomy rules/approvals remain authoritative. Remove revokes the Composio connected account; Turn off/Disconnect is local only.
- `bash` is approval-gated, **not sandboxed**; inside Docker it runs as an unprivileged user in the back container,
  with access to its workspace volume and network.
- Subagents can be given only provider `mcp` integrations with a non-empty `tools_cache`; any other provider (for
  example Composio) or an empty cache is rejected by `spawn_agent` ("cannot be delegated"), so the parent does the
  work itself.
- Embeddings live in pgvector; semantic ranking is an exact filtered scan in PostgreSQL (no ANN index yet — dimensions
  can vary per embedding model and the corpus is small). Single user, no login (localhost only).
- Memory extraction is batched/deferred; rolling summaries are heuristic (compaction uses the summarization role model).
- The browser smoke test covers the UI against the mock API only; the real e2e covers the backend separately.

## How to run the gates
```bash
scripts/quality.sh fast     # ruff + tsc
scripts/quality.sh full     # fast + import-linter + contract + unit tests + next build + npm run verify
cd back && pytest tests     # unit tests (excludes the 2 env-dependent ones: test_startup needs DATABASE_URL/keys,
                            # and the pre-existing registry download test)
cd back && pytest tests/test_contract.py
# e2e needs a Postgres, the fake provider on :9101 and the app with API_KEY=testkey, EMBEDDED_WORKER=true:
python -m uvicorn tests.fake_provider:app --port 9101
python -m uvicorn app.main:app --port 8000
python tests/e2e.py
```
