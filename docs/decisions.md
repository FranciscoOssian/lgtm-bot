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

## 4. Backlog (ideas, not decided)
Migrate remaining screens/forms from legacy classes to Tailwind + shadcn primitives (Button, Input, Select, Dialog replacing `confirm()`, Tabs); per-agent shape choice; richer motion for task completion; 
Dialog component to replace `confirm()`; i18n (pt-BR); landing page; push notifications for approvals (needs HTTPS + web-push keys); pgvector for embeddings; login for multi-user/remote exposure.

## 5. Open assumptions
- **A-01** SSE `run_start`/`done` payload fields beyond `type` are consumed only partially by the UI (`done` ends the stream). Settle by reading `RunEvent` in the snapshot if more is needed.
- **A-02** MCP catalog entries are `verified:false` until exercised against real servers.
- **A-03** Docker/Podman builds are untested in the authoring sandbox (see `STATUS.md`).
- **A-04** Real LLM providers were not exercised (fake provider only).
- **A-05** PWA install on a phone was not tested on a real device; manifest/icons/service worker are checked by the smoke test only.
