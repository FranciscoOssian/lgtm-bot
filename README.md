# Personal Agent

A **persistent, proactive personal agent** with open model providers — inspired by the product experience of OpenAI's *Dots* and Anthropic's *Duet* (based on their public descriptions, not on access to those products). One agent that remembers you, works in the background after you close the tab, messages you first, and asks before sensitive actions according to rules you set once.

```
.
├── docker-compose.yml     db + back + front, one command
├── setup.sh               generates .env with random secrets (once)
├── AGENTS.md              rules + commands + skills index for humans and AI agents (CLAUDE.md/GEMINI.md point to it)
├── docs/                  product-spec · system-spec · api-contract · decisions · api/openapi.v1.json  (whole system)
├── .agents/skills/        api-contract-sync · ux-guardrails · browser-verify · new-tool · spec-maintenance
├── back/                  FastAPI + LangGraph harness, scheduler, memory, MCP, STT   (Dockerfile, docs/)
├── front/                 Next.js UI + BFF proxy                                       (Dockerfile, docs/)
└── STATUS.md              what was verified, what was not, known limits  ← read this
```

## Run (Docker / Podman — recommended)

```bash
./setup.sh
docker compose up -d --build          # Fedora/Podman: podman compose up -d --build
```
Open **http://localhost:3000**, then **Settings → Providers**: pick a preset (e.g. DeepSeek), paste your key, add a model (e.g. `deepseek-chat`), press **Test**. Go to **Home** and say what you need.

**Fedora notes**
- Docker: `sudo dnf install docker-compose-plugin` after adding Docker's repo, or use Podman: `sudo dnf install podman podman-compose` (then `podman compose …`; rootless works).
- SELinux: the compose file uses *named volumes*, which avoid label/uid problems. If you switch the workspace to a host folder, append `:z` to the mount.
- Services bind to `127.0.0.1` only. Don't expose them to a network (the shell tool is approval-gated, **not sandboxed**).
- Logs: `docker compose logs -f back`. Stop: `docker compose down` (data stays in volumes; `down -v` deletes it).

## External Postgres (Neon, Supabase, RDS…) instead of the local container
In `.env`: delete the `COMPOSE_PROFILES=local` line and set `DATABASE_URL` to the URL your provider shows (`postgresql://…?sslmode=require` works; it is adapted automatically). Then `docker compose up -d --build` starts only `back` and `front`. Tables are created on first start in an empty database. Keep `SECRET_KEY` safe: the encrypted provider keys live in that database. Needs compose ≥ 2.20 (`required: false`).

## Run without Docker (development)
Needs Postgres 15+ (e.g. `docker compose up -d db` plus a published port, or a local install), Python 3.12, Node 22. See `back/README.md` and `front/README.md`.

## What you get
Home (brief, “needs you”, working now, coming up) · Main thread (one continuous conversation) · Channels (one per work stream) · Inbox (approvals + updates) · Scheduled (tz-aware) · Connectors (MCP) · Memory (inspectable) · Activity · Usage · Settings with **Autonomy rules** (Do it / Ask me / Never per category). Landing page: intentionally not built yet.

## Working on it (contract-first)
The API is typed (OpenAPI snapshot in `docs/api/openapi.v1.json`); the front-end is generated/checked against it. Change an API: `cd back && python scripts/export_openapi.py`, then `cd front && npm run gen:api && npm run typecheck`. UI changes: `npm run verify` (mock API + browser smoke at desktop and phone size). Details in `AGENTS.md`. This was built fast, as a one-shot test: expect rough edges (see `STATUS.md`).

## Voice (dictation)
Pick the engine on first use of the mic, or in Settings → Voice (per device): the browser's own speech recognition, **Whisper on this machine** (faster-whisper in the back container; the model downloads on first use into the `whisper` volume; build without it using `--build-arg WITH_WHISPER=0`), or Deepgram (needs your API key).

## Phone / install (PWA)
The UI is responsive and installable. Browsers only offer "Install" on **HTTPS** (or `localhost`); dictation needs it too. On a phone, put a TLS tunnel/reverse proxy in front (Tailscale Serve, Caddy…) — `http://<lan-ip>:3000` will load but not install. Never expose the stack to the open internet without adding login: there is none yet.

## Safety in one paragraph
Browser → Next.js proxy (holds the API key) → Python backend. Provider keys are encrypted at rest and never returned to the browser. File tools are confined to the agent workspace. Sensitive categories default to *Ask*; unattended runs wait for you in the Inbox instead of acting. Content from tools, files and the web is treated as data, never as instructions.
