# Deploy to a GCP VM

`deploy.sh` builds lgtm-bot here and deploys it to a GCP Compute Engine instance using **only the gcloud
CLI** (`gcloud compute ssh` / `gcloud compute scp`): no SSH keys, no scp, no config files. Nothing here is
a secret; the `.env` with keys lives only on the VM (created on the first deploy, never printed).

## First time on the VM

- Docker + the `docker compose` plugin installed; the SSH user (your gcloud account, e.g. `ossian_neto`)
  is in the `docker` group.
- `gcloud` installed and logged in (`gcloud auth login`), project set. gcloud manages the SSH key for you.

## Deploy

```bash
./deploy/deploy.sh                 # lists instances with gcloud, you pick one, deploy
./deploy/deploy.sh agente          # deploy to the instance named agente
./deploy/deploy.sh --dry-run       # show the commands, change nothing
```

Options: `-z ZONE`, `-u USER`, `-d DIR` (default `~/deploy`), `--no-build`, `--help`.
Environment: `VPS_HOST` (instance), `VPS_ZONE`, `VPS_USER`, `VPS_DIR`, `DATABASE_URL`,
`FRONTEND_ORIGINS`, `VAPID_SUBJECT`.

On the first deploy it asks for `DATABASE_URL` (hidden input; **leave empty to use the `db` container on
the VM**), `FRONTEND_ORIGINS` and `VAPID_SUBJECT`, generates `API_KEY`, `SECRET_KEY` and the VAPID keys,
and writes `~/deploy/.env` on the VM. With an external Postgres, pass `DATABASE_URL` (or set it as an
environment variable); then `COMPOSE_PROFILES` is not set. Later deploys only change `IMAGE_TAG`. Back
that file up: `SECRET_KEY` decrypts provider keys stored in the database.

## What it does

1. `docker compose build back front` with `IMAGE_TAG=<short sha>` (tags `lgtm-bot-back:<sha>`,
   `lgtm-bot-front:<sha>`).
2. Sends `docker-compose.yml` with `gcloud compute scp`; creates/updates `.env` on the VM.
3. `docker save | gcloud compute ssh <instance> --command "docker load"`.
4. `docker compose up -d --remove-orphans` in the VM directory (never `down`; other stacks untouched).
5. Prunes old `lgtm-bot-*` images, keeping the last 2.
