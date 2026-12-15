#!/usr/bin/env bash
# Creates ./.env with random secrets (once). Safe to re-run: never overwrites.
set -euo pipefail
cd "$(dirname "$0")"
if [ -f .env ]; then echo ".env already exists — keeping it."; exit 0; fi
rnd() { head -c 48 /dev/urandom | base64 | tr -d '/+=\n' | head -c 44; }
umask 077
printf 'API_KEY=%s\nSECRET_KEY=%s\nCOMPOSE_PROFILES=local   # local Postgres container. For an external DB: delete this line and set DATABASE_URL\n# DATABASE_URL=postgresql://user:pass@host/dbname?sslmode=require\n' "$(rnd)" "$(rnd)" > .env
echo "Created .env (random API_KEY and SECRET_KEY). Keep SECRET_KEY: it encrypts the provider keys stored in the database."
echo "Next: docker compose up -d --build   (Podman: podman compose up -d --build)  → http://localhost:3000"
