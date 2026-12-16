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
- Fixed system-wide (Spinner, Tile, Sheet, Chips, API timeout) and guarded by new smoke checks: spinner must be moving (normal and reduced motion), elapsed seconds after 3 s, every opened dialog must fit or scroll, an opened disclosure must come into view, wheel scrolls overflowing chips. Verified: `tsc`, `next build`, `npm run verify` green. Not verified: on the owner's Fedora/GNOME setup itself.

## Second review fixes (2026-12-16, afternoon)
- Fixed: blank gaps in the chat (empty/HTML-only rounds; work now grouped per turn); composer now shrinks back after sending; runs that end without an answer say why (also after reload); model sheet fits on desktop and scrolls with a real wheel on mobile; Activity no longer an endless chain.
- Verified: pytest (contract incl. new `usage.stop` and `events?days=`), tsc, next build, `npm run verify` with new checks (no blank turns, one work line per turn, stop reason shown, composer shrinks, model sheet fits / wheel-scrolls, activity bounded).
- NOT verified: against the real back end and DeepSeek. The cause of the owner's blank gaps is a hypothesis (rounds whose text was empty or was tag-like and dropped by the Markdown renderer); the UI now shows whatever text exists, so a next occurrence will be visible instead of blank. Backend e2e against Postgres not re-run.
