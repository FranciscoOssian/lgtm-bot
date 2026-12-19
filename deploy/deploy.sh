#!/usr/bin/env bash
# deploy.sh — build lgtm-bot locally and deploy it to a GCP Compute Engine instance.
# Uses only the gcloud CLI (no ssh keys, no scp): gcloud compute ssh / gcloud compute scp.
#
#   ./deploy/deploy.sh            pick the instance from `gcloud compute instances list` and deploy
#   ./deploy/deploy.sh agente     deploy to the instance named agente
#   ./deploy/deploy.sh --dry-run  show what would run
#
# Requirements: gcloud (logged in, project set), docker + compose locally; docker on the VM.
set -euo pipefail

DRY_RUN=0
NO_BUILD=0
ZONE="${VPS_ZONE:-}"
INSTANCE="${VPS_HOST:-}"
USER_NAME="${VPS_USER:-}"
DIR="${VPS_DIR:-~/deploy}"

log()  { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m!!\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[1;31mxx\033[0m %s\n' "$*" >&2; exit 1; }
need() { command -v "$1" >/dev/null 2>&1 || die "missing dependency: $1"; }

usage() {
  cat <<'EOF'
Usage: deploy.sh [options] [instance]

  (no args)        pick the GCP instance and deploy
  instance         GCP instance name (e.g. agente)
  -z, --zone Z     zone (default: found with gcloud compute instances list)
  -u, --user U     SSH user on the VM (default: your gcloud account name)
  -d, --dir D      directory on the VM (default: ~/deploy)
  --dry-run        show what would run; change nothing
  --no-build       skip the local docker build
  --help           this text

Environment: VPS_HOST (instance), VPS_USER, VPS_DIR, DATABASE_URL, FRONTEND_ORIGINS, VAPID_SUBJECT
EOF
}

ask() { # ask "question" [default]
  local q="$1" def="${2:-}" ans=""
  if [ -n "$def" ]; then read -r -p "$q [$def]: " ans || true; printf '%s\n' "${ans:-$def}"
  else read -r -p "$q: " ans || true; printf '%s\n' "$ans"; fi
}

ask_secret() {
  local q="$1" ans=""
  read -r -s -p "$q: " ans || true; printf '\n' >&2; printf '%s\n' "$ans"
}

run() { # run a command, or print it in dry-run mode
  if [ "$DRY_RUN" = 1 ]; then printf '   [dry-run] %s\n' "$*"; else "$@"; fi
}

gssh() { # gssh <remote command...>
  local -a cmd=(gcloud compute ssh "$INSTANCE" ${ZONE:+--zone "$ZONE"} ${USER_NAME:+--ssh-flag="-o User=$USER_NAME"} --command "$*")
  if [ "$DRY_RUN" = 1 ]; then printf '   [dry-run] %s\n' "${cmd[*]}"; return 0; fi
  "${cmd[@]}"
}

gscp() { # gscp <local file> <remote path>
  local -a cmd=(gcloud compute scp "$1" "$INSTANCE:$2" ${ZONE:+--zone "$ZONE"} ${USER_NAME:+--ssh-flag="-o User=$USER_NAME"})
  if [ "$DRY_RUN" = 1 ]; then printf '   [dry-run] %s\n' "${cmd[*]}"; return 0; fi
  "${cmd[@]}"
}

pick_instance() {
  [ -n "$INSTANCE" ] && return 0
  local name zone nat i n
  local -a names=() zones=() nats=()
  echo "GCP instances:" >&2
  while IFS=, read -r name zone nat; do
    [ -n "$name" ] || continue
    names+=("$name"); zones+=("$zone"); nats+=("$nat")
    printf '  %d) %s (%s, %s)\n' "${#names[@]}" "$name" "$zone" "${nat:-no external IP}" >&2
  done < <(gcloud compute instances list --format='csv(name,zone.basename(),networkInterfaces[0].accessConfigs[0].natIP)' 2>/dev/null)
  [ "${#names[@]}" -gt 0 ] || die "no instances listed (is gcloud configured?)"
  n="$(ask "Which instance" 1)"
  i=$((n-1)); [ "$i" -ge 0 ] && [ "$i" -lt "${#names[@]}" ] || die "invalid choice"
  INSTANCE="${names[$i]}"; ZONE="${zones[$i]}"
}

repo_dir() {
  local d="$PWD"
  while [ "$d" != "/" ]; do
    [ -f "$d/back/Dockerfile" ] && [ -f "$d/front/Dockerfile" ] && [ -f "$d/docker-compose.yml" ] && { printf '%s\n' "$d"; return 0; }
    d="$(dirname "$d")"
  done
  return 1
}

tag() { git -C "$REPO" rev-parse --short=7 HEAD; }

env_get() { sed -n "s/^$1=//p" | head -1; }

vapid_keys() {
  python3 -c '
import base64
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives import serialization
b = lambda d: base64.urlsafe_b64encode(d).rstrip(b"=").decode()
k = ec.generate_private_key(ec.SECP256R1())
pub = k.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
print("VAPID_PUBLIC_KEY=" + b(pub))
print("VAPID_PRIVATE_KEY=" + b(k.private_numbers().private_value.to_bytes(32, "big")))
' 2>/dev/null || true
}

deploy() {
  local tag; tag="$(tag)"
  local compose="$REPO/docker-compose.yml"

  if [ "$NO_BUILD" != 1 ]; then
    log "Building images (tag $tag)"
    run env IMAGE_TAG="$tag" docker compose -f "$compose" build back front
  fi

  log "Preparing $DIR on $INSTANCE"
  gssh "mkdir -p '$DIR'"

  log "Sending docker-compose.yml"
  gscp "$compose" "$DIR/docker-compose.yml"

  log "Checking $DIR/.env"
  local remote_env=""; [ "$DRY_RUN" = 1 ] || remote_env="$(gssh "cat '$DIR/.env' 2>/dev/null || true" || true)"
  local need_new=0
  grep -q '^API_KEY=.' <<<"$remote_env" || need_new=1
  grep -q '^SECRET_KEY=.' <<<"$remote_env" || need_new=1
  grep -q '^VAPID_PRIVATE_KEY=.' <<<"$remote_env" || need_new=1
  if [ "$need_new" = 1 ]; then
    log "Creating $DIR/.env (secrets are not printed)"
    local api_key secret_key vapid_pub vapid_priv db_url origins subject profiles=""
    api_key="$(env_get API_KEY <<<"$remote_env")"; [ -n "$api_key" ] || api_key="$(head -c 48 /dev/urandom | base64 | tr -d '/+=\n' | head -c 44)"
    secret_key="$(env_get SECRET_KEY <<<"$remote_env")"; [ -n "$secret_key" ] || secret_key="$(head -c 48 /dev/urandom | base64 | tr -d '/+=\n' | head -c 44)"
    vapid_pub="$(env_get VAPID_PUBLIC_KEY <<<"$remote_env")"; vapid_priv="$(env_get VAPID_PRIVATE_KEY <<<"$remote_env")"
    if [ -z "$vapid_priv" ] || [ -z "$vapid_pub" ]; then
      local vv; vv="$(vapid_keys)"
      vapid_pub="$(printf '%s\n' "$vv" | sed -n 's/^VAPID_PUBLIC_KEY=//p')"
      vapid_priv="$(printf '%s\n' "$vv" | sed -n 's/^VAPID_PRIVATE_KEY=//p')"
    fi
    db_url="$(env_get DATABASE_URL <<<"$remote_env")"
    [ -n "$db_url" ] || db_url="${DATABASE_URL:-}"
    [ -n "$db_url" ] || db_url="$(ask_secret "DATABASE_URL (external Postgres; leave empty for the local db container)")"
    if [ -z "$db_url" ]; then
      profiles="COMPOSE_PROFILES=local"
      db_url="postgresql+asyncpg://agent:agent@db:5432/agent"
    fi
    origins="$(env_get FRONTEND_ORIGINS <<<"$remote_env")"; [ -n "$origins" ] || origins="${FRONTEND_ORIGINS:-$(ask "FRONTEND_ORIGINS" "http://localhost:3000,http://127.0.0.1:3000")}"
    subject="$(env_get VAPID_SUBJECT <<<"$remote_env")"; [ -n "$subject" ] || subject="${VAPID_SUBJECT:-$(ask "VAPID_SUBJECT" "mailto:admin@localhost")}"
    local envfile; envfile="$(mktemp)"; umask 077
    {
      printf 'API_KEY=%s\n' "$api_key"
      printf 'SECRET_KEY=%s\n' "$secret_key"
      [ -n "$profiles" ] && printf '%s\n' "$profiles"
      printf 'DATABASE_URL=%s\n' "$db_url"
      printf 'FRONTEND_ORIGINS=%s\n' "$origins"
      printf 'VAPID_PUBLIC_KEY=%s\n' "$vapid_pub"
      printf 'VAPID_PRIVATE_KEY=%s\n' "$vapid_priv"
      printf 'VAPID_SUBJECT=%s\n' "$subject"
      printf 'IMAGE_TAG=%s\n' "$tag"
    } >"$envfile"
    if [ "$DRY_RUN" = 1 ]; then printf '   [dry-run] (write %s/.env on %s)\n' "$DIR" "$INSTANCE"
    else gssh "umask 077 && cat > '$DIR/.env'" <"$envfile"; fi
    rm -f "$envfile"
    warn "The .env lives only on the VM. Back it up: SECRET_KEY decrypts provider keys stored in the database."
  else
    log "Updating IMAGE_TAG in $DIR/.env"
    gssh "sed -i '/^IMAGE_TAG=/d' '$DIR/.env' && printf 'IMAGE_TAG=%s\n' '$tag' >> '$DIR/.env'"
  fi

  log "Shipping images to $INSTANCE"
  if [ "$DRY_RUN" = 1 ]; then printf '   [dry-run] docker save lgtm-bot-back:%s lgtm-bot-front:%s | gcloud compute ssh %s --command "docker load"\n' "$tag" "$tag" "$INSTANCE"
  else
    docker save "lgtm-bot-back:$tag" "lgtm-bot-front:$tag" | gcloud compute ssh "$INSTANCE" ${ZONE:+--zone "$ZONE"} ${USER_NAME:+--ssh-flag="-o User=$USER_NAME"} --command "docker load"
  fi

  log "Starting the stack (up -d, never down)"
  gssh "cd '$DIR' && IMAGE_TAG='$tag' docker compose up -d --remove-orphans"

  log "Pruning old lgtm-bot images (only lgtm-bot-*, keeping the last 2)"
  gssh "docker images --format '{{.Repository}}:{{.Tag}}' 'lgtm-bot-back' 'lgtm-bot-front' | grep -v ':$tag$' | sort -t: -k2 | head -n -2 | xargs -r docker rmi 2>/dev/null || true"

  log "Done: lgtm-bot $tag is running on $INSTANCE ($DIR)"
}

main() {
  local -a args=()
  while [ $# -gt 0 ]; do
    case "$1" in
      -z|--zone) ZONE="${2:?}"; shift 2;;
      -u|--user) USER_NAME="${2:?}"; shift 2;;
      -d|--dir)  DIR="${2:?}"; shift 2;;
      --dry-run) DRY_RUN=1; shift;;
      --no-build) NO_BUILD=1; shift;;
      --help) usage; exit 0;;
      -*) die "unknown option: $1 (try --help)";;
      *) INSTANCE="$1"; shift;;
    esac
  done
  need gcloud; need docker
  docker compose version >/dev/null 2>&1 || die "docker compose plugin is required"
  REPO="$(repo_dir)" || die "run this from inside the lgtm-bot checkout"
  [ -n "$INSTANCE" ] || pick_instance
  if [ -z "$ZONE" ]; then ZONE="$(gcloud compute instances describe "$INSTANCE" --format='value(zone.basename())' 2>/dev/null || true)"; fi
  if [ -z "$USER_NAME" ]; then USER_NAME="$(gcloud config get-value account 2>/dev/null | sed 's/@.*//')"; fi
  [ -n "$USER_NAME" ] || die "could not determine the SSH user (use -u)"
  log "Target: $INSTANCE ($ZONE) as $USER_NAME, dir $DIR"
  deploy
}

main "$@"
