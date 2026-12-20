# STATUS — what is verified and what is not

## Verified (run in the build sandbox)
- **Backend e2e, 14 checks, against real PostgreSQL 16 with a scripted fake provider** (`back/tests/e2e.py`): API key enforced; key masking; streaming + usage/cost; read tool + reasoning; approval allow/deny; autonomy rules (ask / never = tool hidden / do it); path traversal blocked; memory save + keyword search; `ask_user`; workspace files list/preview/download; `follow_up`; regenerate; **unattended run waiting in the Inbox → approved → result posted to the main thread**; morning brief with timezone (08:30 America/Fortaleza = 11:30 UTC) and Pause; scheduler picks due tasks.
- Backend installs and imports in a clean venv from `requirements.txt`.
- **Contract**: `back/tests/test_contract.py` (snapshot current, every operation has a typed 2xx response, `/api` routes secured, SSE `RunEvent` documented). Backend e2e re-run after typing all routes: all checks OK.
- Frontend: typed client (`schema.d.ts` generated from the snapshot); `tsc --noEmit` and `next build` (standalone) pass. **`npm run verify`** (mock API + production server + Playwright/Chrome): 10 routes × desktop and 390×844 × light and dark — no console errors, no horizontal overflow, tab bar/drawer/sheet behaviors, composer hit-test, streamed reply, tap targets, manifest/icons/service worker served. Screenshots reviewed by eye for mobile (Home, chat, sheet, drawer, Settings, Inbox, Scheduled, Connectors, Usage).
- Earlier (previous build, same engine): MCP stdio client against a local MCP server.

## Redesign (2026-12-15) — what was and wasn't checked
- Checked: `tsc`, `next build`, `npm run verify` (desktop + 390×844, light + dark, mock API); screenshots of Home, chat, plan/files panel (desktop) and sheet (mobile), Settings, Connectors reviewed by eye. Motion (avatar states, ring, panel slide, sheet drag, sliding segmented) is **not** verified by the smoke test — only that nothing breaks; judge it by using the app.
- Not done: full migration of every screen to Tailwind/shadcn primitives (legacy CSS classes still style forms/lists; see decisions Backlog); `AgentDots` is original, not the third-party Dots component (code/license not reachable from the sandbox).

## NOT verified
- **Docker/Podman builds and `docker-compose.yml`** — there is no container runtime in the build sandbox. The Dockerfiles and compose file are written carefully but untested; expect to possibly fix a small thing on first build. Check `docker compose logs back`.
- Real providers (DeepSeek/OpenAI/Anthropic) — only the fake provider was exercised. Embeddings/semantic search, Deepgram dictation, MCP over HTTP, and every catalog entry (`verified:false`) are untested.
- **The browser smoke test runs against a mock API, not the real backend** (the real e2e covers the backend separately). The UI against the real backend + a real provider was not re-run after the mobile redesign.
- **PWA install on a real phone/iOS Safari** not tested. Installability needs HTTPS (localhost exempt). Not visually reviewed: Memory and Activity on mobile; dark theme on mobile beyond the smoke checks.
- `npm run api:pull`, `npm run skills:sync` written but only skills:sync was executed.

## Known limits / deviations
- Dots/Duet are reproduced from **public descriptions**, not from the products.
- No OAuth for connectors (calendar/email servers need tokens you supply). The "morning brief" is only as useful as the apps you connect.
- `bash` is approval-gated, **not sandboxed**; inside Docker it runs as an unprivileged user in the back container, with access to its workspace volume and network.
- Embeddings are float arrays + in-process cosine (pgvector planned). Single user, no login (localhost only). No landing page (deferred).
- Memory extraction is batched/deferred; rolling summaries are heuristic.

## Connectors redesign (2026-12-16)
- Verified: `pytest tests/test_contract.py tests/test_registry.py` (registry paging/dedupe/launch mapping/failure handling against a fake server); `tsc`, `next build`, `npm run verify` (desktop + mobile, light + dark) including a new flow: search → community result → sheet inside viewport → Esc closes → connect a suggestion → row appears → remove. Screenshots reviewed by eye.
- NOT verified: a call to the real MCP Registry (blocked from the sandbox; the user's "HTTPStatusError" could not be reproduced, only made diagnosable and avoided by paging instead of `search=`), connecting real MCP servers from the new sheet, motion quality, backend e2e rerun against Postgres after this change.

## Second redesign (2026-12-16)
- Rebuilt: Home, Tasks (was Scheduled), Memory, Settings (Models, Autonomy, Voice, Agent, Activity and usage), Connectors (store-style discovery), notifications bell, voice (three engines + first-use picker). The Chat screen itself was NOT redesigned; only the voice parts were replaced.
- Verified: `pytest` (contract, registry, stt with a fake socket/model), `tsc`, `next build`, `npm run verify` (mock API; 14 routes incl. redirects; desktop + 390×844; light + dark; flows for bell, task detail/new, memory sheet, first-use voice sheet, connectors). Mobile screenshots reviewed by eye (Home, Tasks, Memory, Connectors, Settings, Voice, Activity, sheets).
- NOT verified: real Whisper model download, speed and the silence threshold (`VOICED_RMS`) with a real microphone; Web Speech on iOS/Android; the dictation text display with real speech; the real MCP Registry; the six new catalog entries; the Tasks and Memory screens against the real backend (mock only); backend e2e against Postgres after these changes; motion quality (only checked that nothing breaks); desktop screenshots were not reviewed as carefully as mobile.
- Not built: Whisper in the browser (see D-25).
- Setup: Whisper needs `WITH_WHISPER=1` (default) at image build and a first-use model download (tiny ~75 MB … medium ~1.5 GB, stored in the `whisper` volume).

## Polish fixes after the owner's screen recording (2026-12-16)
- Found: the "Check that it works" icon became a *static* loader (the tile never animated it, and the reduced-motion rule froze every animation); sheet bodies could not scroll (flex child without `min-height:0`), so opening "Limits and prices" clipped fields; chip rows overflowed with no hint and no wheel scrolling.
- Fixed system-wide (Spinner, Tile, Sheet, Chips, API timeout) and guarded by new smoke checks: spinner must be moving (normal and reduced motion), elapsed seconds after 3 s, every opened dialog must fit or scroll, an opened disclosure must come into view, wheel scrolls overflowing chips. Verified: `tsc`, `next build`, `npm run verify` green. Not verified: on the owner's own desktop setup.

## Second review fixes (2026-12-16, afternoon)
- Fixed: blank gaps in the chat (empty/HTML-only rounds; work now grouped per turn); composer now shrinks back after sending; runs that end without an answer say why (also after reload); model sheet fits on desktop and scrolls with a real wheel on mobile; Activity no longer an endless chain.
- Verified: pytest (contract incl. new `usage.stop` and `events?days=`), tsc, next build, `npm run verify` with new checks (no blank turns, one work line per turn, stop reason shown, composer shrinks, model sheet fits / wheel-scrolls, activity bounded).
- NOT verified: against the real back end and DeepSeek. The cause of the owner's blank gaps is a hypothesis (rounds whose text was empty or was tag-like and dropped by the Markdown renderer); the UI now shows whatever text exists, so a next occurrence will be visible instead of blank. Backend e2e against Postgres not re-run.

## Voice calls (2026-12-16)
- Verified: pytest (TTS cache/encoding/lang mapping, end_call only on calls, draft/task tools), contract regenerated, tsc, next build, `npm run verify` including a full call: open → spoken reply → approval by voice "não" (call continues) → approval "sim" → history kept and in order → 4 s of silence does not end it → "sim, pode encerrar" → agent ends the call. Kokoro measured here in Portuguese (voice pm_alex): ~14 s for the first sentence (model load, now pre-warmed in the background) then ~1.3 s per short sentence on a 2-core machine.
- NOT verified: a real microphone (the test injects recognised text), echo/barge-in with speakers (use headphones if the agent interrupts itself), real cloud voices (OpenAI, ElevenLabs, Deepgram Aura: endpoints and voice lists written from documentation), the yes/no keywords with real speech, end-to-end latency on the owner's machine, the call on a phone.

## Call fixes (2026-12-16, afternoon)
- Fixed: calls stuck after the transcript (end-of-turn timer cancelled by Web Speech's empty partials). Test now goes through the real STT handler path.
- Added: minimise to a pill and keep using the app (verified: navigate to Tasks via the sidebar/drawer, keep talking, reopen; the pill never covers the composer or the menu). Pop-out window (Document PiP) and phone media controls: written, NOT verified (headless Chrome can't open PiP; a playing media session stalls synthetic clicks there, so it is disabled under automation).
- Fixed setup trap: new SECRET_KEY on an old database volume made stored keys unreadable silently. Now reused from ~/.config/lgtm-bot and warned about in logs, Home and Settings.

## Hotfix (2026-12-16, 16:30): the back end did not start
- Cause: in the previous delivery a new startup helper was inserted between `@asynccontextmanager` and `lifespan`, so the app crashed on startup ("The app is up, but the agent server is not answering"; provider presets missing because they come from the back end). Also two missing imports in `routes/data.py` (`asyncio`, `get_setting`) that would break the Kokoro download and the voice list.
- Why tests missed it: unit tests never ran the real app lifespan, and the browser smoke test runs against the mock API.
- Now verified on the real stack: back end started against PostgreSQL 16, `tests/e2e.py` (14 checks, fake provider) ALL OK, new `tests/test_startup.py` runs the real lifespan when `DATABASE_URL` is set, pyflakes shows no undefined names, and the production front end against the real back end loads every screen with no 5xx and shows the provider presets.
- Rule going forward: before a delivery, run `test_startup.py` + `e2e.py` against a real database, not only the mock.

## Call polish (2026-12-16, evening)
- Verified (mock + fake STT through the real handlers): the agent's own words arriving late are not taken as the user; a real utterance right after still works; Allow from the minimised pill answers the approval; the pill keeps its size while the agent talks. Back-end unit tests unchanged (23 + startup).
- NOT verified: echo with real speakers and microphones (the guard is word-overlap based; headphones remain the reliable fix), the pop-out window (headless Chrome cannot open it).


## Web Push notifications (2026-12-18)
- Added: VAPID keygen + RFC 8291 aes128gcm encryption + VAPID JWT in `back/app/webpush.py` (httpx + cryptography only); `push_subscriptions` table; `/api/push/{config,subscribe,test}` routes; fan-out hooks at task finish/disable, `notify_user` and unattended approvals; `sw.js` push/notificationclick/pushsubscriptionchange handlers; Settings → Agent toggle with honest states and a test button; `setup.sh` generates/reuses VAPID keys; compose/env/README docs.
- Verified: `pytest tests/test_push.py` (keygen, JWT, encryption decrypted as a browser does, send statuses incl. 410 and network error), `test_contract.py` (snapshot regenerated, 59 paths), existing backend unit tests (27 passed); startup against the real Postgres (Neon) created the table; push routes exercised end to end against the real app + DB (config → subscribe → devices → test send with a fake push service → unsubscribe); front `tsc`, `next build`, `npm run verify` (desktop + 390×844, light + dark; sw.js handlers and the settings toggle are asserted).
- NOT verified: delivery to a real device/browser (no real push service call from here), iOS Safari installed-PWA behavior, real VAPID keys from Google/Apple/Mozilla endpoints, and the UI look of the new settings rows (screenshots not reviewed by eye in this session).

## Deploy to a GCP VM (2026-12-18)
- Added: `deploy/deploy.sh` (~100 lines, gcloud only: build, `gcloud compute scp` of the compose, `.env` creation on the VM only when missing, gzip'd `docker save | gcloud compute ssh ... docker load` of only the images the VM lacks, `up -d --remove-orphans`, prune of `lgtm-bot-*` keeping this build and the previous one), `deploy/README.md`, root `docker-compose.yml` gains `image:` + `build:`.
- Removed: GitHub Actions workflow and GHCR registry mode (tried; SSH key setup was not worth it), SSH/scp key handling (gcloud manages the key).
- Verified (fake `gcloud`/`docker` that run the "remote" side locally): new VM, second deploy keeps `.env`/`SECRET_KEY`, front-only change skips the back image, prune, `$` in `DATABASE_URL`, ssh failure aborts without touching `.env`.
- NOT verified: a real `gcloud compute ssh`/`scp` run against the e2-micro and a real `docker compose build` of the full back image in this session.

## Web Push fix (2026-12-19)
- Bug: `encrypt_payload` put the delimiter byte before the data (RFC 8188 §2 says after), so browsers could not decrypt any push. The test had the same mistake. Fixed; verified against `http_ece`.
- Also: a malformed subscription no longer aborts the whole fan-out (and `/push/test`); re-sync from the page no longer renames the device to "Device"; fire-and-forget push tasks are kept referenced; one `notify()` (`app/notify.py`) creates the in-app row and the push at all three sites.
- NOT verified on a real device: delivery through FCM/Apple. Test with Settings → Agent → Push notifications → Send a test.

## Harness hardening from issue #2 (2026-12-19)
- Done: lossless chunked summarizer (`back/app/memory.py`); extraction from USER lines only + memory/summary framing; cache-stable system blocks + Anthropic history breakpoint (`back/app/providers.py`); read-before-edit enforced in `read_file`/`write_file`/`edit_file` with version header and history reseed; pinned `profile`/`procedural` memory; `allow_session` never unlocks `exec` (front hides the "always allow" option for shell approvals).
- Verified: `pytest tests/test_memory.py tests/test_tools.py tests/test_task_tools.py tests/test_contract.py` (contract unchanged, no OpenAPI change); full `tests` has 2 pre-existing env failures (`test_startup.py` needs SECRET_KEY/API_KEY; `test_registry.py::test_download_saves_copy_and_failure_keeps_list`, present before this change); `tests/e2e.py` against PostgreSQL 16 + fake provider: ALL OK including new "4b allow_session does not unlock exec"; front `tsc`, `next build`, `npm run verify` (desktop + mobile, light + dark): SMOKE OK with new checks ("always allow" visible for a read approval, absent for shell approvals on calls).
- NOT verified: real Anthropic prompt-cache hit rates (`cached` usage field is recorded, but no live provider run); summarizer against a real model (fake `complete_text` in unit tests); existing chats whose old history predates the `[read_file]` header simply need one re-read after upgrade.
- Still open (phase 2, unchanged): `bash` is not sandboxed; spill of large tool output to a file; pruning old tool results before dropping turns in `load_history`; command parsing allowlist; MCP `readonly` treated as a hint.

## Phase 2 + budget + web search (2026-12-19)
- Done: token budget counts new (uncached) tokens + output (was charging the re-sent prompt every round); task default 400k; stop message shows numbers; spill of big tool output to `workspace/.out/<id>.txt` with the pointer at the head; `load_history` shrinks old tool results before dropping turns; `web_search` (Bing HTML → DuckDuckGo → Wikipedia, no key, 10-min cache) and `web_fetch` cleaned like reweb (noise tags, links as `[text](url)`, tracking params stripped, MathML, metadata) — no new dependency; tool crashes are logged; OpenAPI regenerated (task `token_budget` default 150000 → 400000), front types regenerated.
- Verified: `pytest tests/test_websearch.py tests/test_budget.py tests/test_memory.py tests/test_tools.py tests/test_task_tools.py tests/test_contract.py` → 40 passed; `tests/e2e.py` against PostgreSQL 16 + fake provider: ALL OK (new 4b allow_session, 5b web_search, 5c spill); live `web_search`/`web_fetch` against Bing and docs.python.org / pt.wikipedia.org (pages returned as compact text, ~8k chars for the asyncio docs page); SSRF guard blocks 127.0.0.1; front `tsc`, `next build`, `npm run verify` SMOKE OK.
- NOT verified: real Anthropic prompt-cache hit rate (needs a live key); Bing may throttle heavy use (fallbacks exist; no key/rate-limit contract); job boards like Indeed answer 403 to bots (search still returns title/snippet, page fetch is empty); the summarizer with a real model (fake `complete_text`).
- Still open (phase 2): `bash` is not sandboxed (same container; DB creds and `/proc/1/environ` reachable); command-parse allowlist; MCP `readonly` as a hint; evals with attacks.

## Critical review fixes (2026-12-20)
- Item 1 (imports): the push fan-out moved out of `routes/` to `back/app/push.py` (`routes/push.py` keeps only HTTP routes and imports it; `routes/push_hooks.py` deleted). `agent.py` and `notify.py` import `app.push`; no module outside `routes/` imports `routes`. The `builtin → scheduler → agent` cycle is broken: `compute_next` lives in `app/schedule.py` (imported at top by `builtin.py` and re-exported by `scheduler.py`), `scheduler.py` no longer imports `agent` at top — `run_task` resolves `app.runtime.start_run`, which `agent.py` binds at import (a forwarding function, so a patched `agent.start_run` still wins) and `worker.py` imports `agent` so the standalone worker registers it. Verified: AST scan of `app/` shows 0 top-level import cycles; `import app.worker`, `app.main`, `app.scheduler`, `app.agent` all boot.
- Item 4 (layers): `back/.importlinter` with one contract (`routes are a leaf layer`: app.* → app.routes forbidden). Verified KEPT; a temporary `from .routes import push` in `notify.py` was flagged (app.worker → scheduler → notify → routes.push) and reverted.
- Item 2 (behavior tests): `back/tests/test_agent_behavior.py` (no DB): `decide()` allow/ask/deny incl. per-tool policy, session allow softening only `ask`, MCP + schedule categories; `run_tools()` unknown tool, deny rule, ask + allow/allow_session/deny/timeout verdicts, `allow_session` for non-exec vs `bash`, `ask_user` interactive / headless / cancelled while waiting, cancel before and during a tool call, `ToolError` vs unexpected exception vs timeout, spill, `call_model()` max_iterations / token budget / deadline / cancelled. `test_push.py` also covers `push_notification` fan-out and no-loop no-op; `test_agent_behavior.py` checks `scheduler.py` has no top-level agent/builtin import and the runtime hand-off.
- Item 3 (lint): `back/ruff.toml` (select E,F,I,B,UP; the compact-style rules E501/E701/E702/E731/E741, B008/B018/B904/B905 and the UP rewrites are ignored); 16 pre-existing unused imports removed, imports sorted (I001) in `app/`, `tests/` and `scripts/`. `scripts/quality.sh [fast|full]`: fast = ruff + `tsc`; full adds import-linter, `test_contract.py`, the unit tests (2 pre-existing env failures excluded), `next build` and `npm run verify`. ruff/lint-imports are NOT in `requirements.txt` (runtime image); install with `uv pip install ruff import-linter` in the venv.
- Item 5 (SSE): `front/src/lib/api/stream.ts#consumeRunStream(runId, onEvent, { signal, from, stop })`; `Chat.tsx` and `useCall.ts` both call it (no more duplicated parser). Stop is after `done` by default; abort is not an error; a final frame without a trailing blank line is flushed.
- Verified: `scripts/quality.sh full` → ruff ok, tsc ok, import-linter 1 kept, contract 3 passed, unit tests 89 passed (1 deselected: `test_registry.py::test_download_saves_copy_and_failure_keeps_list` is a pre-existing env failure), `next build` ok, `npm run verify` SMOKE OK (desktop + mobile, light + dark; `NODE_PATH` pointed at a /tmp playwright-core install + `CHROME_PATH=/usr/bin/google-chrome`).
- NOT verified: `tests/e2e.py` against a real Postgres + fake provider after the scheduler/runtime change (no DB reachable in this session — the standalone `worker.py` path in particular is only covered by the import/boot check); push delivery to a real device.
