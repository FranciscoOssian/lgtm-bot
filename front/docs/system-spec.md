# Frontend — System Spec (as built)

Whole-system spec: `/docs/system-spec.md`. UI rules: `ux-guidelines.md`, `design-system.md`. Contract: `/docs/api-contract.md`.

**Stack:** Next.js 16 (App Router) · React 19 · TypeScript · react-markdown + remark-gfm · Tailwind v4 (utilities + theme, no preflight) + shadcn-style Radix primitives + `motion` + lucide + Geist Sans, over CSS variables (light/dark via `data-theme`, persisted in localStorage, pre-paint script avoids flash). Theme preference is `light | dark | system` (`lib/theme.ts`): System follows `prefers-color-scheme` live and is the default when nothing is stored; Settings → Agent has a Light/Dark/System segmented control and the sidebar button cycles the three. Legacy class CSS in `globals.css` migrates incrementally.

**BFF:** `src/app/api/[...path]/route.ts` proxies `/api/*` to `BACKEND_URL`, adds `X-API-Key` from `BACKEND_API_KEY` (server-side only), streams SSE untouched, forwards `content-disposition`, rejects `.`/`..` segments. The browser never sees the key.

**Routes:** `/` Home · `/chat` main thread · `/c/[id]` channel (`/c/new` creates on first send) · `/inbox` · `/scheduled` · `/connectors` · `/memory` · `/activity` · `/usage` · `/settings`.

**Chat runtime:** `POST …/messages` → `{run_id}` → fetch-stream `/api/runs/{id}/stream` (parsed SSE frames: assistant_start, text_delta, reasoning_delta, tool_call, approval_request, question_request, tool_result, usage, todo_update, workspace_changed, done). Reattaches to an active run on reload; polls every 12 s for messages the agent posted by itself. Sends the browser timezone with each message.

**Dictation:** AudioWorklet → PCM16 16 kHz → WebSocket to the backend (`ws(s)://<host>:8000/ws/stt`, ticket from the BFF). Override with `NEXT_PUBLIC_BACKEND_WS_URL` at build time.

**Build:** `output: "standalone"`; Dockerfile = node:22-alpine multi-stage, non-root.

**API access (contract-first):** `src/lib/api/schema.d.ts` is generated (`npm run gen:api`) from `/docs/api/openapi.v1.json`; `src/lib/api/client.ts` exposes `api.get/post/put/patch/delete(path, {path, query, json})` with compile-time checked paths/params/bodies/responses, `ApiError`, `runStreamUrl`, `fileDownloadUrl`. Pages use `useGet(path, opts, intervalMs)` (`lib/ui.tsx`) and `S["Schema"]` types. No `any`.

**Responsive shell:** ≥ 801 px sidebar (collapsible); ≤ 800 px bottom tab bar (hidden in chats) + drawer + bottom-sheet side panel. See `ux-guidelines.md` §3.

**PWA:** `src/app/manifest.ts`, `public/{sw.js,offline.html,icons/*}`, `components/PwaRegister.tsx`, `viewport` export in `layout.tsx`. HTTPS required for install (localhost exempt).

**Verification:** `npm run mock:api` (tools/mock-api) and `npm run verify` (tools/verify: production server + Playwright smoke, desktop + 390×844, light + dark; screenshots in tools/verify/out).
