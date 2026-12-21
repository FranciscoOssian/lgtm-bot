# Deploy to a GCP VM

```bash
./deploy/deploy.sh INSTANCE [-z ZONE] [-u USER] [-d DIR]
```

Builds the images on this machine, sends them to the VM and restarts the stack there. Only `gcloud`
(logged in, project set) and `docker` are needed here, and docker with the compose plugin on the VM.
`gcloud compute ssh/scp` manages the SSH key; there is nothing to set up by hand.

- `INSTANCE`: the VM name (run without it to list your instances).
- `-z`: zone (default: looked up with `gcloud compute instances list`).
- `-u`: SSH user on the VM (default: whatever gcloud picks).
- `-d`: directory on the VM, relative to the user's home (default `deploy`).

## Notes

- Deploys are manual and local, through this script only: no GitHub Actions, no registry, no SSH keys set up by hand.
- Each deploy is isolated: it runs `docker compose up -d --remove-orphans` in its own directory, prunes only
  `lgtm-bot-*` images (keeping the current and the previous build) and never touches other stacks on the VM.
- If `gcloud compute ssh` answers `Permission denied (publickey)`, the SSH user is wrong: pass `-u` with the VM's
  login (check with `gcloud compute ssh INSTANCE --zone ZONE --command whoami`).

## What it does

1. `docker compose build back front`, tagged with the commit (`-dirty` is added if there are uncommitted changes).
2. Copies `docker-compose.yml` to the VM.
3. Sends only the images the VM does not already have (same image ID = unchanged, so a front-only change
   does not resend the back image), gzip'd through `gcloud compute ssh ... docker load`.
4. `.env` on the VM: **created only if missing**, otherwise kept; later deploys only change `IMAGE_TAG`
   and add the Web Push (VAPID) keys if they are missing.
5. `docker compose up -d --remove-orphans` in that directory (never `down`).
6. Removes old `lgtm-bot-*` images, keeping this build and the previous one. Nothing else on the VM is touched.

## First deploy on a new VM

It asks for two things, or reads them from the environment:

- `DATABASE_URL` (hidden input). Empty = a Postgres container on the VM.
- `FRONTEND_ORIGINS`: every address you open the app at, e.g. `https://<machine>.<tailnet>.ts.net`.
  Sign-in with connectors only returns to these.

`VAPID_SUBJECT` (e.g. `mailto:you@example.com`) is optional. `API_KEY`, `SECRET_KEY` and the VAPID keys are
generated on the VM and never printed. **Back up `DIR/.env`**: `SECRET_KEY` decrypts the provider keys stored in
the database. If ssh fails at any step the script stops; it never recreates the `.env` on its own.
