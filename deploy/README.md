# Deploy to a VPS

`deploy.sh` builds lgtm-bot here, ships it to a VPS over SSH and starts it there. This is the deploy for
this agent only: nothing here touches other stacks on the VPS. Nothing in this folder is a secret: the
`.env` with keys lives only on the VPS (created on the first deploy, never printed).

## First time on the VPS

- Docker + the `docker compose` plugin installed; the SSH user is in the `docker` group.
- SSH access with a key (the script lists `~/.ssh/*.pub` and asks which one, or pass `-k`).
- That is all. No git clone, no repo on the server: the script sends `docker-compose.yml` and the images.

## Local (build here, ship the images)

```bash
./deploy/deploy.sh                 # pick the VPS (gcloud lists instances if installed) and deploy
./deploy/deploy.sh agent           # same, non-interactive once host/user/key are given
./deploy/deploy.sh --yes --host 203.0.113.7 --user me agent
./deploy/deploy.sh --dry-run agent # show the commands, change nothing
```

On the first deploy it asks for `DATABASE_URL` (hidden input; **leave empty to use the `db` container on
the VPS**), `FRONTEND_ORIGINS` and `VAPID_SUBJECT`, generates `API_KEY`, `SECRET_KEY` and the VAPID keys,
and writes `~/deploy/.env` on the VPS. With an external Postgres, pass `DATABASE_URL` (or set it as an
environment variable); then `COMPOSE_PROFILES` is not set. Later deploys only change `IMAGE_TAG`. Back
that file up: `SECRET_KEY` decrypts provider keys stored in the database.

## What is preserved

- `docker compose up -d --remove-orphans` only: no `down`, no global prune. Volumes (`whisper`, `kokoro`)
  and the local `db` container keep running; only `back`/`front` are recreated. The compose file on the
  VPS is the repository's own `docker-compose.yml`; `IMAGE_TAG` in `.env` picks the image.
- Old images are pruned with a filter limited to `lgtm-bot-*` (the two most recent are kept).
- Only `~/deploy` (or `VPS_DIR`) and the `lgtm-bot-*` images are touched; other stacks on the VPS are
  left alone. The `workspace` folder is on the host (`./workspace`) so another container can mount the
  same folder.
