# Decisions, directives and assumptions

Format: **D-xx** decision (context → decision → consequence) · **A-xx** open assumption (what, where in code, how to settle). Append; don't rewrite history.

## 1. Product / process directives (from the owner)
- **D-01 Open providers, persistent proactive agent** inspired by public descriptions of OpenAI Dots and Anthropic Duet (never by access to the products). Not a coding agent.
- **D-02 One zip / one repo**: `docs/` at root; `front/` and `back/` each with `docs/`; Docker Compose at root; Podman friendly; landing page deferred.
- **D-03 Working name is provisional** ("Personal Agent"). Don't bake it into identifiers beyond the UI title/manifest.
- **D-04 Process standardization** was adopted from a reference project's *method* (docs set, skills, contract workflow, mock + browser verification), **not** its design, names or business rules.

## 2. Architecture
- **D-10 Contract-first API.** Context: the front was written against an untyped API ("prototype"). Decision: every route has a Pydantic `response_model`, enums are Literals, SSE events are a discriminated union, `X-API-Key` is a security scheme; snapshot `docs/api/openapi.v1.json` is committed and guarded by `back/tests/test_contract.py`. The front generates `schema.d.ts` with `openapi-typescript` (`--default-non-nullable false`, so fields with defaults are optional in requests) and uses a typed client. Consequence: API changes are a two-step, compiler-guided workflow; untyped routes fail CI.
- **D-11 Typed config endpoints** replace generic `/config/{key}`. Context: a `{value: any}` wrapper hid the shape. Decision: `GET/PUT /api/config/{rules,agent,roles,routing,stt}`, body = the object. Consequence: Settings must send a full `RulesConfig`; omitted → defaults.
- **D-12 BFF proxy** keeps the API key server-side; the browser only talks to Next.js.
- **D-13 One permission system**: 7 autonomy categories × allow/ask/block; per-MCP-tool policy overrides; unattended runs park approvals in the Inbox.
- **D-14 Runs are background tasks with replayable SSE**; the UI reattaches after reload and polls (12 s) for agent-initiated messages.

## 3. UI / mobile
- **D-20 Mobile is first-class** (superseded visually by D-25, behavior rules still apply) (prior version was "very bad on mobile", "vibe-coded look"). Bottom tab bar + drawer + bottom sheet, safe areas, `100dvh`, ≥44 px targets, 16-px inputs, no hover-only actions, SVG icons instead of emoji, inset-list pattern. Desktop layout unchanged except polish.
- **D-21 Visual change policy**: no changes to existing visuals/behavior unless a considerable quality jump (layout shifts between LLM rounds). See `front/docs/ux-guidelines.md` §8.
- **D-22 Installable PWA** with a minimal service worker (offline page only; `/api` never cached). Requires HTTPS except on localhost.
- **D-23 Enter sends on desktop, newline on mobile.**
- **D-24 Verification = real browser** (`npm run verify`: mock API + production server + Playwright at desktop and 390×844, light/dark) rather than type-check alone.

- **D-25 Visual redirection (2026-12-15).** Context: the first UI read as "Claude/Anthropic" (cream + terracotta + serif) and had a fixed Progress/Files tab block. Directive: structure like the market's AI chat products (quiet sidebar, plain assistant text, pill composer), color of our own (neutral + amber), **minimum visual noise**, **motion that communicates**, use shadcn-style components. Decision: new tokens (design-system §1), Geist Sans, no serif, fills over borders, lucide icons, animated agent face (`AgentDots`) as the state indicator, `ProgressRing`, sliding `Segmented`, collapsible/closed-by-default plan & files panel (single scroll with sections, no tabs), Tailwind v4 without preflight so legacy CSS migrates incrementally. Consequence: this is a deliberate exception to D-21 (visual change policy) requested by the owner.
- **D-26 Dots**: the owner pointed to a third-party "Dots" component set as inspiration. Its code/license were not accessible from the sandbox (registry blocked, license page silent on Dots), so `AgentDots` is an **original** implementation of the idea (animated face with blinking/looking eyes). If the owner confirms the free license and installs the original via the shadcn CLI, swap it behind the same `state` API.
- **D-27 shadcn**: components follow the shadcn pattern (Radix + Tailwind + cva + `cn`) hand-written; migration of the remaining legacy-CSS screens to utilities is incremental (Backlog).
- **D-28 Connectors = one flow**: a single screen (search · Connected · Suggested · Add your own) replaces the four tabs. Add/connect and manage happen in one `Sheet` (modal on desktop, draggable bottom sheet on mobile). Anything not connectable yet (OAuth-only catalog entries) is hidden, not teased. Catalog blurbs are one short line; setup instructions live in the sheet's fields.
- **D-29 Registry = local snapshot**: the official MCP Registry says it is for aggregators (scrape about hourly, keep your own copy, no uptime guarantee). The back-end therefore pages `GET /v0.1/servers?limit=100&cursor=…` in the background, keeps a snapshot in memory, and `GET /api/mcp/registry-search` searches it locally. Only entries this app can run (remote HTTPS URL, npm via `npx`, PyPI via `uvx`) are kept. Failures keep the stale snapshot and report the HTTP status. The old per-keystroke `search=` call was replaced because it surfaced as a bare "HTTPStatusError" that could not be diagnosed from the sandbox.
- **D-30 Failed connect rolls back**: adding a connector creates then connects it; if connecting fails the created record is deleted so a retry does not hit "slug exists".

## 4. Backlog (ideas, not decided)
Migrate remaining screens/forms from legacy classes to Tailwind + shadcn primitives (Button, Input, Select, Dialog replacing `confirm()`, Tabs); per-agent shape choice; richer motion for task completion; 
Dialog component to replace `confirm()`; i18n (pt-BR); landing page; push notifications for approvals (needs HTTPS + web-push keys); pgvector for embeddings; login for multi-user/remote exposure.

## 5. Open assumptions
- **A-01** SSE `run_start`/`done` payload fields beyond `type` are consumed only partially by the UI (`done` ends the stream). Settle by reading `RunEvent` in the snapshot if more is needed.
- **A-02** MCP catalog entries are `verified:false` until exercised against real servers.
- **A-03** Docker/Podman builds are untested in the authoring sandbox (see `STATUS.md`).
- **A-04** Real LLM providers were not exercised (fake provider only).
- **A-05** PWA install on a phone was not tested on a real device; manifest/icons/service worker are checked by the smoke test only.
- **A-06** The real MCP Registry could not be called from the authoring sandbox (proxy 403). Paging, dedupe and mapping are unit-tested against a fake server (`back/tests/test_registry.py`); field names read from live data (`_meta` status/updatedAt, `packages[].environmentVariables`, `remotes[].headers`) follow the published `server.json` shape and are read defensively, but were not checked against a live response.

## 6. Second redesign (2026-12-16)
- **D-20 Information language: movement > shape > image > text.** Written into `front/docs/ux-guidelines.md` §0 and the ux-guardrails skill.
- **D-21 Navigation.** Five destinations (Home, Chat, Tasks, Memory, Connectors). The Inbox is gone: approvals sit on Home (`NeedsYou`) and everything else is behind a bell. Usage and Activity merged into Settings → Activity and usage. `/inbox`, `/scheduled`, `/usage`, `/activity` redirect.
- **D-22 Autonomy as presets + a tri-state per rule** (`lib/autonomy.ts`). `commands` stays "ask" in every preset because the shell tool is approval-gated and not sandboxed.
- **D-23 Voice engine is a per-device choice** (browser Web Speech, local Whisper, Deepgram), chosen on first use of the mic or in Settings → Voice. Server engines use `/ws/stt?provider=&model=&lang=`; the API key never leaves the server.
- **D-24 Local Whisper = faster-whisper on CPU in the back container** (`WITH_WHISPER` build arg, `whisper` volume). It re-transcribes the running utterance about once a second; it is not true streaming.
- **D-25 No Whisper-in-the-browser.** Not built: it cannot be tested here (model download), and it adds CDN/wasm supply-chain and bundler risk. Revisit if local Whisper is too heavy for the owner's machine.
- **D-26 Connectors as a store.** Curated catalog first (categories + `popular`), community registry second and clearly labelled "Not reviewed". Signals shown are only what the registry really provides: publisher (derived from the namespace, plain text, not verified), last updated, hosted vs runs-locally. No ratings or download counts exist in the registry and none are invented. Nothing auto-connects.
- **D-27 Tasks screen replaces Scheduled.** "When" is five picture cards, never a cron box; a custom cron already stored is preserved and shown as "Custom schedule".
- **A-07** The six catalog entries added on 2026-12-16 (memory, sequential-thinking, git, deepwiki, ms-learn, firecrawl) were written from memory: `verified:false`.

## 7. After the owner's second review (2026-12-16)
- **D-28 Chat turn = one collapsed line.** All rounds between two user messages render as one Turn: thinking, tool steps and in-between remarks sit behind "Worked · N steps" (opens by itself only while something needs you); only the final answer is in the thread. Tool labels are tense-neutral ("List folder"), so they read right while waiting.
- **D-29 A run never ends silently.** The back end marks the last message of a run that ended without a final answer (`usage.stop`: max_iterations, timeout, token_budget, cancelled, error, no_reply); the thread shows why, with Continue / Retry. `run.final_text` is now the LAST round's text.
- **D-30 Raw HTML in model text is shown as text**, never dropped (react-markdown dropped it, leaving blank gaps).
- **D-31 Fit first, scroll last.** Sheets are laid out to fit the screen (the model limits are a compact grid); scrolling is the fallback and is tested with a real mouse wheel.
- **D-32 Activity is a bounded summary** (five kinds with counts, last six runs, list per kind on demand), not an endless event chain. `GET /api/events` gained `days`.

## Backlog: categorize registry servers with a small model
Owner's idea: classify the community registry into the store's categories with an LLM, using a small, cheap "decision" model rather than the chat model (e.g. an open-weights model the owner called "LAYA", not identified yet, or a hosted small model). This likely means a new model role ("classification") in Settings → Models, run once per registry refresh and cached. Not decided; to discuss.

## 8. Chat work and tasks from chat (2026-12-16, midday)
- **D-33 Work line = trail of step nodes** (icon per kind, colour per state, new nodes pop in); steps open on tap, each step's detail on tap. No status words, no inner scroll.
- **D-34 Approvals are a separate card under the turn**, never inside a fold: action icon + verb + target (the exact command for shell), Allow / Decline, "Always allow this in this chat" as a quiet third option. It scrolls itself into view.
- **D-35 The agent manages tasks from chat**: new tools `list_tasks` (no approval), `update_task` and `delete_task` (follow the "schedule" autonomy rule, like `schedule_task`). The system prompt tells it to propose a task in one sentence when something recurring comes up and to avoid duplicates.
- **D-36 Error runs keep their reason**: `usage.stop_detail` holds the provider/internal error; the thread shows it on tap.
- Backlog update: the "decision model" the owner meant is **Laya** (open-weights, non-autoregressive, typed choice/score/boolean decisions in one forward pass; also hosted by Runware). Candidate for classifying registry servers into store categories. Not decided.

## 9. Tasks by voice/text, and no scroll where content is small (2026-12-16, afternoon)
- **D-37 Scroll only for content that grows** (chat, lists, history). Small surfaces are laid out to fit. Sheet children never shrink (`.sx-body>*{flex-shrink:0}`); the smoke test fails on any element inside a dialog that hides part of itself, and on forms that need scroll.
- **D-38 Chips wrap by default**; one swipeable row only when asked (`scroll`).
- **D-39 Task chat**: Tasks has a composer (text or voice). It opens a throw-away conversation (`kind: "draft"`, `POST /api/conversations {purpose:"task"}`) that is hidden from channel lists and deleted when closed; stale drafts are swept after 6 h. The run uses a short task-only system prompt (no memory retrieval, no integrations, no workspace), only the task tools, at most 6 steps, and skips memory extraction: cheap by design.
- **D-40 Manual form** is now the secondary path ("Form"): what, when (five tiles), time/day/date, and "More" (name, where the result goes, effort Quick/Normal/Deep shown as 1–3 dots, mapping to steps + token budget).

## 10. Motion pass to match the promo (2026-12-16)
- **D-41 Every state change moves.** Shared `Decide` card for approvals (chat and Home): the button sinks under the finger, becomes "Allowed" with a drawn check (or "Declined"), the other option fades, then the card leaves (~0.5 s). Lists, cards, tiles, activity kinds and steps enter in a short cascade; run dots pop; day bars grow; numbers count up (`CountUp`); new rows glow once (`useFresh`); buttons sink on press; the switch thumb overshoots; empty-state icons breathe. Reduced motion turns all of it into cuts, except wait indicators.
- Open question (owner): UI sounds. Not built.

## 11. Voice calls (2026-12-16)
- **D-42 A call is the same chat by voice**: same conversation, agent, tools, rules and memory. `POST …/messages {mode:"call"}` adds a spoken-style prompt and the `end_call` tool (which exists only on calls).
- **D-43 Ending**: the agent may hang up only via `end_call`, and the prompt allows it only after an explicit yes in the user's latest turn. The client never ends a call on silence; a declined action never ends it either. The user can always hang up (button or Esc).
- **D-44 Approvals on a call**: the shared `Decide` card slides up; answer by tapping or by voice (keyword yes/no in Portuguese and English, `lib/call/yesno.ts`; "always" = allow in this chat). Unclear words do nothing and show a hint.
- **D-45 Turn-taking and barge-in**: your turn ends after ~0.9 s without new words; the reply is spoken sentence by sentence while the model still writes (the next sentence is fetched while one plays); speaking over the agent (2+ words that are not an echo of what it is saying) stops it and cancels the run.
- **D-46 Voice out mirrors voice in**: per-device choice of the browser's voice, local Kokoro (open weights, ~350 MB downloaded once into the `kokoro` volume; `WITH_KOKORO` build arg), or a cloud with your key (OpenAI or any OpenAI-compatible speech API, ElevenLabs, Deepgram Aura, which reuses the dictation key). Keys are stored encrypted on the server; `POST /api/tts` speaks one sentence.
- **D-47 Call screen**: opens as a circle from the button; the mascot is driven every frame by real loudness (mouth follows its voice, ring and lean follow yours), thinking/waiting/goodbye are poses, not labels; steps pass by and fade; scrolling up shows a simple call history. With an approval open the face steps back so everything fits.

## 12. Calls that never block the app; secrets that survive reinstalls (2026-12-16)
- **Bug fixed (calls did nothing after the transcript):** Web Speech sends an empty "partial" right after every final; the end-of-turn timer was cancelled by ANY partial, so turns never ended. Now only a non-empty partial cancels it. The smoke test now feeds speech through the same STT handlers in the browser's order (final, then empty partial); the old test injected text past them, which is why it passed.
- **D-48 The call lives at the app level** (`CallHost` in the layout). Minimise it to a draggable pill and keep using the app (other chats, typing, Tasks); it keeps listening and talking. Phones: the page reserves a strip at the top for the pill. Desktop Chrome: "pop out" puts the pill in an always-on-top window (Document Picture-in-Picture) for other tabs and apps. Phones: Media Session controls (mute / hang up) on touch devices only. Esc minimises instead of hanging up.
- **D-49 Secrets survive reinstalling**: `setup.sh` saves API_KEY/SECRET_KEY in `~/.config/lgtm-bot/secrets.env` and reuses them, because the database volume survives deleting containers and unpacking a new copy. Keys that can no longer be decrypted are no longer silent: the backend logs it, Home shows a warning, and Settings → Models asks for the key again on that provider.

## 13. Call polish: echo, pill, pop-out window (2026-12-16)
- **Echo fix**: the agent heard the tail of its own voice as the user, because recognisers deliver words ~1-2 s late and the filter only compared with the sentence being spoken *right now*, and finals were not filtered at all. Now an echo guard remembers the last sentences it said and keeps them "suspect" for 2.5 s after it stops; heard text that mostly matches them is dropped (partials and finals). Barge-in needs 3+ words that are clearly not its own voice. Tapping the face also interrupts.
- **Pill**: fixed size, short state only (never the live text); with an action waiting it shows Allow / Decline buttons in place of mute.
- **Pop-out window**: the CSS is copied as text (a cloned `<link>` had a relative URL that does not load in the new window: wrong font, overflowing buttons). No text in that window: face + actions. The bar on top of that window belongs to Chrome and cannot be styled.


## 14. Web Push notifications (2026-12-18)
- **D-50 Web Push with VAPID, implemented with `httpx` + `cryptography` only** (`back/app/webpush.py`): RFC 8291 aes128gcm encryption and RFC 8292 VAPID JWT are written directly instead of adding `pywebpush`/`py-vapid`. Context: the project already depends on `httpx` and `cryptography`; the extra libraries pull a large dependency tree (http-ece, py-vapid) for ~120 lines of well-specified crypto. Consequence: no new requirements; `back/tests/test_push.py` checks the encryption round-trip as a browser would decrypt it. **Correction (2026-12-19):** the first version put the RFC 8188 delimiter byte *before* the data and the test decrypted with the same mistake, so it passed while no browser could read a push (they were silently dropped). Fixed, and cross-checked once against `http_ece` (the library behind `pywebpush`); keep that in mind when changing `encrypt_payload`: a round-trip test written by the same author proves little.
- **D-51 Push subscriptions live in PostgreSQL** (`push_subscriptions`): endpoint (unique), p256dh, auth, label, user_agent, active flag, created/last_seen, last_error. The keys are public values from the browser; the private VAPID key never leaves the server. 404/410 from the push service deactivates the subscription.
- **D-52 Push is a fan-out of existing notification sites**, not a second source of truth: task finished/disabled, `notify_user`, and unattended approvals call `routes/push_hooks.push_notification` (fire-and-forget task). A push failure is logged and never breaks the run. Approvals from interactive runs stay in the chat (the user is already there).
- **D-53 Enable only from an explicit user gesture** (Settings → Agent → Push notifications). States shown honestly: unsupported, unconfigured (no VAPID), denied, off, on. A test-send button lives next to it. `sw.js` handles `push` (self-contained payload title/body/link/tag), `notificationclick` (focus an existing window and navigate, or open one) and `pushsubscriptionchange` (message to open pages, which re-register on next visibility/sync).
- **D-54 VAPID keys are generated by `setup.sh`** (and appended to an existing `.env` when missing), carried in `docker-compose.yml` and documented in `back/.env.example`. Push requires HTTPS (localhost exempt); iOS needs the PWA installed on the Home Screen (16.4+).

## 15. Deploy to a GCP VM (2026-12-18)
- **D-55 One script, gcloud only**: `deploy/deploy.sh` builds locally and deploys to a GCP Compute Engine instance using only the gcloud CLI (`gcloud compute ssh` / `gcloud compute scp`): no SSH keys to manage, no config files. Images are streamed with `docker save | gzip | gcloud compute ssh <instance> --command "docker load"`, and only the ones whose image ID the VM does not already have (a front-only change does not resend the back image). The root `docker-compose.yml` (shipped with `gcloud compute scp`) selects the image with `image: lgtm-bot-back:${IMAGE_TAG}`; `build:` is only used by a fresh clone (`docker compose up --build`). GitHub Actions / GHCR was tried and removed.
- **D-56 Secrets stay on the VM**: the `.env` is created on the first deploy by the script (random `API_KEY`/`SECRET_KEY` generated on the VM, `DATABASE_URL` from the environment or a hidden prompt — empty means the local `db` container with `COMPOSE_PROFILES=local`) and never leaves the VM. The public repo contains no value. Later deploys keep the file and only change `IMAGE_TAG` (and add VAPID keys, generated inside the backend image, if missing). A failed ssh aborts the deploy: it is never read as "no .env yet", which would replace `SECRET_KEY`.
- **D-57 Deploys never touch other stacks**: the script runs `docker compose up -d --remove-orphans` in its own directory (never `down`), prunes only `lgtm-bot-*` images (keeping this build and the previous one) and never runs a global prune. Anything else on the VM (e.g. the DeepSeek Harness) has its own directory/compose and is left alone.
- **D-58 Instance selection is not hardcoded**: the instance name is an argument (without one the script lists the instances and stops); the zone is looked up with `gcloud compute instances list`; the SSH user is whatever gcloud picks unless `-u` is given.
