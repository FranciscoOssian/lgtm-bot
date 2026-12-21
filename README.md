<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/banner-dark.png">
  <img alt="lgtm-bot — a personal AI agent that works while you sleep. 100% vibe-coded. Reviewed by: LGTM." src="docs/assets/banner-light.png">
</picture>

<p align="center">
  <b>A persistent, proactive personal agent with open model providers.</b><br>
  It remembers you, works in the background after you close the tab, messages you first,<br>
  and asks before doing anything you said it should ask about.
</p>

<p align="center">
  <img alt="AI-written: 100%" src="https://img.shields.io/badge/written%20by-AI-f2b01e">
  <img alt="Human code review: LGTM" src="https://img.shields.io/badge/code%20review-LGTM%20%F0%9F%91%8D-1a1a18">
  <img alt="Lines read by a human: some" src="https://img.shields.io/badge/lines%20read%20by%20a%20human-some-lightgrey">
</p>

---

## Why "lgtm"?

You know the code review where someone scrolls through 2,000 lines, types **LGTM** (_looks good to me_) and hits approve? This whole repository is that review.

I describe what I want, an AI writes it, I look at it for a moment, and I say _looks good to me_. Every file, every test, every pixel. The commit history is a love letter to the Approve button.

It is a joke, and it is also a real tool: I use it every day. Underneath the joke it has the parts a serious project needs, like a typed API contract, tests, a browser smoke test on phone and desktop, docs, and a `docs/gaps.md` that says plainly what nobody has checked yet.

> [!WARNING]
> Vibe-coded means vibe-coded. There is **no login**, and the shell tool asks before running but is **not sandboxed**. Run it on your own machine (localhost or Tailscale). Never put it on the open internet.

## What it does

- **Home**: what needs you, what it is doing right now, what comes next. Approvals show the exact command; tap Allow or Decline.
- **Chat**: all the work it did is one line you can open (a trail of steps); what you read is the answer. Runs that stop without an answer say why.
- **Calls**: talk to the same agent by voice, with the same tools, rules and memory. Interrupt it by talking or tapping its face; approve by voice or by tap; minimise the call and keep using the app.
- **Tasks**: work that runs on its own (every weekday at 8, every Friday…). Say or type it and a throw-away chat with a tiny prompt schedules it; close it and only the task stays.
- **Connectors**: a small store of MCP servers: curated picks by category, plus the community registry (clearly marked "not reviewed").
- **Memory**: everything it remembers about you, searchable, editable, forgettable.
- **Activity and usage**: tokens, estimated cost, model by model, and what it did. Cheap on purpose.
- **Autonomy**: for each kind of action, do it, ask me, or never.

**Also inside:** any OpenAI-compatible or Anthropic provider (DeepSeek, OpenAI, Anthropic, local…), separate models per job, a morning brief, follow-ups it schedules for itself, a workspace of files, and voice in and out that never depends on one specific cloud (browser, local Whisper / Kokoro, or your own API keys). Installable on your phone as a PWA.

<!-- Promo video: edit this README on github.com and drag the mp4 here; GitHub turns it into a player. -->

## How it was built

|                          |                                                                        |
| ------------------------ | ---------------------------------------------------------------------- |
| Lines written by a human | ≈ 0                                                                    |
| Lines read by a human    | some                                                                   |
| Approvals clicked        | all of them                                                            |
| Stack                    | FastAPI · LangGraph · PostgreSQL · Next.js · Tailwind · Radix · motion |
| Process                  | describe → generate → look → **LGTM** → repeat                         |

```
.
├── docker-compose.yml     db + back + front, one command
├── setup.sh               generates .env with random secrets (reused across reinstalls)
├── AGENTS.md              rules + commands + skills index for humans and AI agents (CLAUDE.md/GEMINI.md point to it)
├── docs/                  product-spec · system-spec · api-contract · decisions · gaps (what is verified or not) · api/openapi.v1.json
├── .agents/skills/        api-contract-sync · ux-guardrails · browser-verify · new-tool · spec-maintenance
├── back/                  FastAPI + LangGraph harness, scheduler, memory, MCP, voice in/out
└── front/                 Next.js UI + BFF proxy
```

## Run (Docker / Podman — recommended)

```bash
./setup.sh
docker compose up -d --build          # Podman: podman compose up -d --build
```

Open **http://localhost:3000**, then **Settings → Models → Add**: pick a provider (e.g. DeepSeek), paste your key, tick the models you want, press **Check that it works**. Go to **Home** and say what you need.

**Docker / Podman notes**

- Docker needs the compose plugin (v2.20+). Podman works too: install `podman` and `podman-compose`, then use `podman compose …` (rootless works).
- SELinux: the compose file uses _named volumes_ for caches, which avoid label/uid problems. The workspace is a host folder (`./workspace`) with `:z` so it can be shared with another container (chown it to uid 10001 or use podman's `:U`).
- Services bind to `127.0.0.1` only. Don't expose them to a network (the shell tool is approval-gated, **not sandboxed**).
- Logs: `docker compose logs -f back`. Stop: `docker compose down` (data stays in volumes; `down -v` deletes it). Reinstalling from a new copy keeps working: `setup.sh` reuses the secrets saved in `~/.config/lgtm-bot/secrets.env`, so keys stored in the database stay readable.

## External Postgres (Neon, Supabase, RDS…) instead of the local container

In `.env`: delete the `COMPOSE_PROFILES=local` line and set `DATABASE_URL` to the URL your provider shows (`postgresql://…?sslmode=require` works; it is adapted automatically). Then `docker compose up -d --build` starts only `back` and `front`. Tables are created on first start in an empty database; the database must offer the **pgvector** extension (Neon/Supabase do; on RDS enable it first) — `init_db` runs `CREATE EXTENSION IF NOT EXISTS vector` and migrates legacy float-array embeddings. Keep `SECRET_KEY` safe: the encrypted provider keys live in that database. Needs compose ≥ 2.20 (`required: false`).

## Run without Docker (development)

Needs Postgres 15+ (e.g. `docker compose up -d db` plus a published port, or a local install), Python 3.12, Node 22. See `back/README.md` and `front/README.md`.

## Working on it (contract-first)

The API is typed (OpenAPI snapshot in `docs/api/openapi.v1.json`); the front-end is generated/checked against it. Change an API: `cd back && python scripts/export_openapi.py`, then `cd front && npm run gen:api && npm run typecheck`. UI changes: `npm run verify` (mock API + browser smoke at desktop and phone size). Details in `AGENTS.md`. Expect rough edges: `docs/gaps.md` says, honestly, what was verified and what was not.

## Voice (dictation)

Pick the engine on first use of the mic, or in Settings → Voice (per device): the browser's own speech recognition, **Whisper on this machine** (faster-whisper in the back container; the model downloads on first use into the `whisper` volume; build without it using `--build-arg WITH_WHISPER=0`), or Deepgram (needs your API key).

## Voice calls

Tap the phone button in a chat (or on Home) to talk to the same agent by voice: same tools, rules and memory. Talk over it to interrupt. Approvals can be answered by tapping or by saying yes/no; declining never ends the call, and the agent only hangs up after asking and hearing a yes. Choose how it speaks in **Settings → Voice → Speaking**: the browser's voice, a local voice (Kokoro, free, downloads ~350 MB once; build without it with `--build-arg WITH_KOKORO=0`), or OpenAI / any OpenAI-compatible API, ElevenLabs, Deepgram Aura with your key. Headphones help: without them the agent may hear itself. Minimise the call (or press Esc) to keep using the app while you talk; on desktop Chrome you can pop it out over other windows.

## Phone / install (PWA)

The UI is responsive and installable. Browsers only offer "Install" on **HTTPS** (or `localhost`); dictation needs it too. On a phone, put a TLS tunnel/reverse proxy in front (Tailscale Serve, Caddy…) — `http://<lan-ip>:3000` will load but not install. Never expose the stack to the open internet without adding login: there is none yet.

## Push notifications

With the PWA in the background or closed, notifications (finished tasks, `notify_user`, unattended approvals) arrive through Web Push. It needs **HTTPS** (localhost exempt), a browser with PushManager, and VAPID keys on the server: `./setup.sh` (or the first deploy to a VM) generates them and adds them to an existing `.env` when missing — restart the stack after adding them. Set `VAPID_SUBJECT` to your real email (`mailto:you@example.com`): it is sent to the push services as your contact, and some reject a placeholder. Enable it per device in **Settings → Agent → Push notifications** (explicit toggle; the state — unsupported / not configured / blocked / off / on — is shown) and use **Send a test**. On iPhone, push only works with the app **installed on the Home Screen** (iOS 16.4+) and opened from there; Android and desktop Chromium browsers work from the browser or the installed app. Keys are stored in the `push_subscriptions` table; a subscription the push service reports as gone (404/410) is deactivated. The in-app bell and polling keep working as a fallback.

## Deploy to a VPS

`./deploy/deploy.sh INSTANCE` builds lgtm-bot here and updates a GCP Compute Engine instance using only the gcloud CLI (no SSH keys to manage). Only images that changed are sent. Nothing secret is in the repo: the `.env` (API key, `SECRET_KEY`, database URL, VAPID keys) is created on the VM on the first deploy, kept on later ones, and never printed. Other stacks on the same VM are untouched (no `down`, prune limited to `lgtm-bot-*`). Details: [deploy/README.md](deploy/README.md).

## Safety in one paragraph

Browser → Next.js proxy (holds the API key) → Python backend. Provider keys are encrypted at rest and never returned to the browser. File tools are confined to the agent workspace. Sensitive categories default to _Ask_; unattended runs wait for your approval instead of acting. Content from tools, files and the web is treated as data, never as instructions.

## Regenerating the banner and the video

All from `front/`. Banner: `node tools/readme/banner.mjs`. Promo video: `npm run build && node tools/readme/plates.mjs` (captures the real UI with demo data), then `node tools/readme/video.mjs out.mp4`. Sound: `python tools/readme/voices.py` (Kokoro TTS), `AUDIO_DIR=… python tools/readme/soundtrack.py`, then `ffmpeg -i out.mp4 -i $AUDIO_DIR/mix.wav -c:v copy -c:a aac -b:a 192k -shortest promo.mp4`. Needs Chrome, `playwright-core` and an ffmpeg with libx264.

---

<p align="center"><sub>Built by <a href="https://github.com/FranciscoOssian">@FranciscoOssian</a> Reviewed by: LGTM.</sub></p>
