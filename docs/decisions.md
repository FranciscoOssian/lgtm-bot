# Decisions, directives and assumptions

Format: **D-xx** decision (context → decision → consequence) · **A-xx** open assumption (what, where in code, how to settle). Append; don't rewrite history.

## 1. Product / process directives (from the owner)
- **D-01 Open providers, persistent proactive agent** inspired by public descriptions of OpenAI Dots and Anthropic Duet (never by access to the products). Not a coding agent.
- **D-02 One zip / one repo**: `docs/` at root; `front/` and `back/` each with `docs/`; Docker Compose at root; Fedora/Podman friendly; landing page deferred.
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
