# front — web app

Next.js 16 (App Router) + React 19. Docs: `docs/system-spec.md`, `docs/product-spec.md`.

**Docker:** built from the repo root (`../README.md`). **Dev:** create `.env.local` with
```
BACKEND_URL=http://127.0.0.1:8000
BACKEND_API_KEY=<same as the backend API_KEY>
```
then `npm ci && npm run dev` → http://localhost:3000. The browser only talks to `/api/*` (a catch-all route that adds the key server-side and streams SSE). Dictation opens a WebSocket straight to the backend (port 8000 on the same host, single-use ticket).
