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
