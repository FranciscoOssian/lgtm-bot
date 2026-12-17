#!/usr/bin/env bash
# Creates ./.env with random secrets. Safe to re-run: never overwrites an existing .env.
#
# The secrets are ALSO kept in ~/.config/lgtm-bot/secrets.env and reused from there. Why: the database lives in a Docker volume
# that survives deleting containers and unpacking a new copy of this folder. Provider keys in that database are encrypted with
# SECRET_KEY, so a NEW SECRET_KEY on an OLD volume would make them unreadable. Reusing the saved secrets keeps them readable.
set -euo pipefail
cd "$(dirname "$0")"
STORE="${XDG_CONFIG_HOME:-$HOME/.config}/lgtm-bot"
if [ -f .env ]; then echo ".env already exists — keeping it."; exit 0; fi
rnd() { head -c 48 /dev/urandom | base64 | tr -d '/+=\n' | head -c 44; }
umask 077
if [ -f "$STORE/secrets.env" ]; then
  # shellcheck disable=SC1091
  . "$STORE/secrets.env"
  echo "Reusing the secrets saved in $STORE/secrets.env (so keys stored in the database stay readable)."
else
  API_KEY="$(rnd)"; SECRET_KEY="$(rnd)"
  mkdir -p "$STORE"; printf 'API_KEY=%s\nSECRET_KEY=%s\n' "$API_KEY" "$SECRET_KEY" > "$STORE/secrets.env"
  echo "Created new secrets and saved a copy in $STORE/secrets.env."
  if (docker volume ls -q 2>/dev/null || podman volume ls -q 2>/dev/null) | grep -q '_pgdata$'; then
    echo "WARNING: a database volume from an earlier install exists. Keys saved there were encrypted with a different SECRET_KEY"
    echo "         and will show as 'needs the key again' in Settings → Models. Re-enter them, or delete the volume to start fresh:"
    echo "         docker compose down -v"
  fi
fi
printf 'API_KEY=%s\nSECRET_KEY=%s\nCOMPOSE_PROFILES=local   # local Postgres container. For an external DB: delete this line and set DATABASE_URL\n# DATABASE_URL=postgresql://user:pass@host/dbname?sslmode=require\n# Connector registry (docs/registry.md): public list, or the raw URL of your own registry.json\nREGISTRY_URL=https://gist.githubusercontent.com/FranciscoOssian/52f9d572ab33035964e6ddcb68a1ff74/raw/registry.json\n# Every address you open the app at (sign-in returns only to these). With Tailscale add https://<machine>.<tailnet>.ts.net\nFRONTEND_ORIGINS=http://localhost:3000,http://127.0.0.1:3000\n' "$API_KEY" "$SECRET_KEY" > .env
echo "Created .env. Next: docker compose up -d --build   (Podman: podman compose up -d --build)  → http://localhost:3000"
