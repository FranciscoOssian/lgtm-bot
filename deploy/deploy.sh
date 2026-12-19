#!/usr/bin/env bash
# deploy.sh — build this repo locally (or pull CI-built images) and start it on a VPS.
#
#   ./deploy/deploy.sh                 menu: pick the VPS and deploy lgtm-bot
#   ./deploy/deploy.sh agent           deploy lgtm-bot
#   ./deploy/deploy.sh --registry ...  pull images on the VPS (built by CI) instead of shipping them
#
# Local mode: builds lgtm-bot-{back,front}:<sha>, streams the images over SSH (docker save | ssh docker load),
# creates ~/deploy/.env on the first deploy (secrets are generated there and never printed), starts the stack.
# Registry mode: expects the images to be pushed already (ghcr.io/<owner>/lgtm-bot-*); the VPS pulls them.
#
# The VPS gets the repository's own docker-compose.yml (image: + build:); the image is pulled or loaded
# under the name in IMAGE_NS/IMAGE_TAG, so compose uses it and never builds on the server.
# Nothing in this file is a secret. The .env lives only on the VPS. DATABASE_URL can come from the
# environment (CI secrets) or be typed at the prompt on a first local deploy.
set -euo pipefail

REMOTE_ROOT_DEFAULT="~/deploy"
CACHE_FILE="${XDG_CONFIG_HOME:-$HOME/.config}/lgtm-deploy/hosts.env"

DRY_RUN=0
NO_BUILD=0
FORCE_YES=0
REGISTRY_MODE=0
REMOTE_HOST="${VPS_HOST:-}"
REMOTE_USER="${VPS_USER:-$(id -un)}"
SSH_KEY="${SSH_KEY:-}"
REMOTE_DIR="${REMOTE_DIR:-}"
REPO_DIR="${REPO_DIR:-}"
IMAGE_NS="${IMAGE_NS:-}"          # e.g. ghcr.io/owner/lgtm-bot  (registry mode)

log()  { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m!!\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[1;31mxx\033[0m %s\n' "$*" >&2; exit 1; }
need() { command -v "$1" >/dev/null 2>&1 || die "missing dependency: $1"; }

usage() {
  cat <<'EOF'
Usage: deploy.sh [options] [agent]

  (no args)        interactive menu: pick the VPS and deploy lgtm-bot
  agent            deploy lgtm-bot (same as the menu)
  -h, --host H     VPS host (IP or name)
  -u, --user U     SSH user on the VPS (default: current user)
  -k, --key K      SSH private key (default: pick from ~/.ssh/*.pub)
  -d, --dir D      directory on the VPS for the service (default: ~/deploy)
  --registry       images were pushed by CI; the VPS pulls them (needs IMAGE_NS, IMAGE_TAG)
  --image-ns NS    registry namespace, e.g. ghcr.io/owner/lgtm-bot (default: ghcr.io/<owner>/lgtm-bot)
  --tag T          image tag (default: short commit sha)
  --dry-run        show what would run; change nothing
  --no-build       skip the local build (use existing images)
  -y, --yes        don't ask for confirmation
  --help           this text

Environment: VPS_HOST, VPS_USER, SSH_KEY, REMOTE_DIR, REPO_DIR, LGTM_REPO_URL,
             IMAGE_NS, IMAGE_TAG, DATABASE_URL (external Postgres; unset = local db container),
             FRONTEND_ORIGINS, VAPID_SUBJECT
EOF
}

# ---------- small helpers ----------

run() { # run a command, or print it in dry-run mode
  if [ "$DRY_RUN" = 1 ]; then printf '   [dry-run] %s\n' "$*"; else "$@"; fi
}

ask() { # ask "question" [default]
  local q="$1" def="${2:-}" ans=""
  if [ "$FORCE_YES" = 1 ] && [ -n "$def" ]; then printf '%s\n' "$def"; return; fi
  if [ -n "$def" ]; then read -r -p "$q [$def]: " ans || true; printf '%s\n' "${ans:-$def}"
  else read -r -p "$q: " ans || true; printf '%s\n' "$ans"; fi
}

ask_secret() { # read a value without echoing it
  local q="$1" ans=""
  read -r -s -p "$q: " ans || true; printf '\n' >&2; printf '%s\n' "$ans"
}

confirm() {
  [ "$FORCE_YES" = 1 ] && return 0
  local ans=""; read -r -p "$1 [y/N]: " ans || true
  case "$ans" in y|Y|yes|YES) return 0;; *) return 1;; esac
}

ssh_opts() {
  SSH_OPTS=(-o ConnectTimeout=10 -o StrictHostKeyChecking=accept-new)
  [ -n "$SSH_KEY" ] && SSH_OPTS+=(-i "$SSH_KEY")
}
rsh() { # rsh <remote command...>   (runs on the VPS)
  local target="$REMOTE_USER@$REMOTE_HOST"
  if [ "$DRY_RUN" = 1 ]; then printf '   [dry-run] ssh %s %s\n' "$target" "$*"; return 0; fi
  ssh "${SSH_OPTS[@]}" "$target" "$@"
}

# ---------- discovery: repo, images, VPS ----------

find_repo() { # REPO_DIR: checkout containing back/ and front/
  local d="${REPO_DIR:-$PWD}"
  while [ "$d" != "/" ]; do
    if [ -f "$d/back/Dockerfile" ] && [ -f "$d/front/Dockerfile" ] && [ -f "$d/docker-compose.yml" ]; then REPO_DIR="$d"; return 0; fi
    d="$(dirname "$d")"
  done
  return 1
}

clone_repo() {
  need git
  local url="${LGTM_REPO_URL:-https://github.com/FranciscoOssian/lgtm-bot.git}" tmp
  tmp="$(mktemp -d)"; log "Cloning $url into $tmp"
  git clone --depth 1 "$url" "$tmp/lgtm-bot" >/dev/null 2>&1 || die "clone failed"
  REPO_DIR="$tmp/lgtm-bot"
}

project_tag() { # short commit sha of the repo (or IMAGE_TAG)
  [ -n "${IMAGE_TAG:-}" ] && { printf '%s\n' "$IMAGE_TAG"; return; }
  (cd "$REPO_DIR" && git rev-parse --short=7 HEAD 2>/dev/null || date +%s)
}

image_ns() { # registry namespace: ghcr.io/<owner>/lgtm-bot (lowercase: Docker image names cannot have capitals)
  local ns="${IMAGE_NS:-}"
  if [ -z "$ns" ]; then
    local owner=""
    if [ -n "$REPO_DIR" ] && [ -d "$REPO_DIR/.git" ]; then
      owner="$(cd "$REPO_DIR" && git remote get-url origin 2>/dev/null | sed -n 's#.*github.com[:/]\([^/]*\)/.*#\1#p')"
    fi
    [ -n "$owner" ] || owner="${GITHUB_REPOSITORY_OWNER:-owner}"
    ns="ghcr.io/$owner/lgtm-bot"
  fi
  printf '%s\n' "$ns" | tr '[:upper:]' '[:lower:]'
}

list_pubkeys() { # prints "<keyfile>\t<comment>" lines
  local f
  for f in "$HOME"/.ssh/*.pub; do
    [ -f "$f" ] || continue
    printf '%s\t%s\n' "$f" "$(awk '{print $NF}' "$f" | head -1)"
  done
}

pick_key() {
  [ -n "$SSH_KEY" ] && return 0
  local -a files=() labels=(); local line f i
  while IFS=$'\t' read -r f _; do files+=("$f"); labels+=("${f##*/}"); done < <(list_pubkeys)
  if [ "${#files[@]}" = 0 ]; then SSH_KEY=""; return 0; fi
  echo "SSH keys found:" >&2
  for i in "${!files[@]}"; do printf '  %d) %s\n' "$((i+1))" "${labels[$i]}" >&2; done
  local n; n="$(ask "Which key (number, or path)" 1)"
  if [[ "$n" =~ ^[0-9]+$ ]] && [ "$n" -ge 1 ] && [ "$n" -le "${#files[@]}" ]; then
    SSH_KEY="${files[$((n-1))]%.pub}"
  else SSH_KEY="$n"; fi
}

gcloud_bin() { # find gcloud even if not on PATH in this shell
  command -v gcloud 2>/dev/null && return 0
  local c; for c in /tmp/google-cloud-sdk/bin/gcloud "$HOME/google-cloud-sdk/bin/gcloud" "$HOME/.local/google-cloud-sdk/bin/gcloud" /opt/google-cloud-sdk/bin/gcloud /usr/lib/google-cloud-sdk/bin/gcloud; do
    [ -x "$c" ] && { printf '%s\n' "$c"; return 0; }
  done
  return 1
}

pick_host() { # fills REMOTE_HOST from gcloud list or prompt
  [ -n "$REMOTE_HOST" ] && return 0
  local g name zone ext tmp; local -a names=() zones=() ips=()
  if g="$(gcloud_bin)"; then
    tmp="$(mktemp)"
    if timeout 25 "$g" compute instances list --format='csv(name,zone.basename(),networkInterfaces[0].networkIP)' >"$tmp" 2>/dev/null; then
      while IFS=, read -r name zone ext; do [ -n "$name" ] && names+=("$name") && zones+=("$zone") && ips+=("$ext"); done <"$tmp"
    fi
    rm -f "$tmp"
  else
    warn "gcloud not found; you can still type a host."
  fi
  if [ "${#names[@]}" -gt 0 ]; then
    echo "GCP instances:" >&2
    local i; for i in "${!names[@]}"; do printf '  %d) %s (%s, %s)\n' "$((i+1))" "${names[$i]}" "${zones[$i]}" "${ips[$i]}" >&2; done
    printf '  0) type a host manually\n' >&2
    local n; n="$(ask "Which VPS" 1)"
    if [[ "$n" =~ ^[0-9]+$ ]] && [ "$n" -ge 1 ] && [ "$n" -le "${#names[@]}" ]; then
      REMOTE_HOST="${ips[$((n-1))]:-${names[$((n-1))]}}"
      return 0
    fi
  fi
  REMOTE_HOST="$(ask "VPS host (IP or name)" "${VPS_HOST:-}")"
  [ -n "$REMOTE_HOST" ] || die "no host given"
}

# ---------- lgtm-bot ----------

env_get() { # env_get <name> < file -> value or empty
  sed -n "s/^$1=//p" | head -1
}

vapid_keys() { # prints "VAPID_PUBLIC_KEY=... VAPID_PRIVATE_KEY=..." lines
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

agent_build() { # build local images tagged lgtm-bot-{back,front}:<sha>
  local tag; tag="$(project_tag)"
  log "Building images (tag $tag)"
  # IMAGE_TAG selects the image name in docker-compose.yml, so compose tags the result as
  # lgtm-bot-back:<sha> / lgtm-bot-front:<sha>.
  run env IMAGE_TAG="$tag" docker compose -f "$REPO_DIR/docker-compose.yml" build back front
}

agent_ship_and_up() {
  local tag dir cfile ns
  tag="$(project_tag)"
  cfile="$REPO_DIR/docker-compose.yml"
  dir="$REMOTE_DIR"
  if [ "$REGISTRY_MODE" = 1 ]; then ns="$(image_ns)"; else ns="lgtm-bot"; fi

  if [ "$REGISTRY_MODE" != 1 ]; then
    if [ "$NO_BUILD" != 1 ]; then
      agent_build
    else
      log "Skipping build (--no-build); using existing images tagged $tag"
    fi
    if [ "$DRY_RUN" != 1 ]; then
      local img
      for img in "lgtm-bot-back:$tag" "lgtm-bot-front:$tag"; do
        docker image inspect "$img" >/dev/null 2>&1 || die "image $img not found locally (build it, or drop --no-build)"
      done
    fi
  else
    log "Registry mode: the VPS will pull ${ns}-back:$tag and ${ns}-front:$tag"
  fi

  log "Creating $dir on $REMOTE_HOST"
  rsh "mkdir -p '$dir'"

  log "Sending docker-compose.yml"
  if [ "$DRY_RUN" = 1 ]; then printf '   [dry-run] scp %s %s:%s/docker-compose.yml\n' "$cfile" "$REMOTE_USER@$REMOTE_HOST" "$dir"
  else
    scp -q "${SSH_OPTS[@]}" "$cfile" "$REMOTE_USER@$REMOTE_HOST:$dir/docker-compose.yml"
  fi

  # .env on the VPS: existing values are kept; missing ones are generated/asked for.
  # DATABASE_URL can come from the environment (CI secrets); never echoed.
  log "Checking $dir/.env on the VPS"
  local remote_env=""
  if [ "$DRY_RUN" != 1 ]; then remote_env="$(rsh "cat '$dir/.env' 2>/dev/null || true" || true)"; fi
  local need_new=0
  grep -q '^API_KEY=.' <<<"$remote_env" || need_new=1
  grep -q '^SECRET_KEY=.' <<<"$remote_env" || need_new=1
  grep -q '^VAPID_PRIVATE_KEY=.' <<<"$remote_env" || need_new=1
  if [ "$need_new" = 1 ] || [ "$DRY_RUN" = 1 ]; then
    log "Creating/updating $dir/.env on the VPS (secrets are not printed)"
    local api_key secret_key vapid_pub vapid_priv db_url origins subject
    api_key="$(env_get API_KEY <<<"$remote_env")"; [ -n "$api_key" ] || api_key="$(head -c 48 /dev/urandom | base64 | tr -d '/+=\n' | head -c 44)"
    secret_key="$(env_get SECRET_KEY <<<"$remote_env")"; [ -n "$secret_key" ] || secret_key="$(head -c 48 /dev/urandom | base64 | tr -d '/+=\n' | head -c 44)"
    vapid_pub="$(env_get VAPID_PUBLIC_KEY <<<"$remote_env")"; vapid_priv="$(env_get VAPID_PRIVATE_KEY <<<"$remote_env")"
    if [ -z "$vapid_priv" ] || [ -z "$vapid_pub" ]; then
      local vv; vv="$(vapid_keys)"
      vapid_pub="$(printf '%s\n' "$vv" | sed -n 's/^VAPID_PUBLIC_KEY=//p')"
      vapid_priv="$(printf '%s\n' "$vv" | sed -n 's/^VAPID_PRIVATE_KEY=//p')"
      [ -n "$vapid_pub" ] || warn "could not generate VAPID keys (python3 + cryptography missing); push will be disabled"
    fi
    # Database: DATABASE_URL from the environment (CI secrets) or typed at the prompt; if left empty
    # the stack runs its own Postgres container (COMPOSE_PROFILES=local + the default URL).
    db_url="$(env_get DATABASE_URL <<<"$remote_env")"
    if [ -z "$db_url" ]; then
      db_url="${DATABASE_URL:-}"
      if [ -z "$db_url" ]; then
        if [ "$FORCE_YES" = 1 ]; then
          db_url="postgresql+asyncpg://agent:agent@db:5432/agent"
        else
          db_url="$(ask_secret "DATABASE_URL (external Postgres; leave empty to use the local db container)")"
        fi
      fi
    fi
    local profiles=""
    if [ -z "$db_url" ] || [ "$db_url" = "postgresql+asyncpg://agent:agent@db:5432/agent" ]; then
      profiles="COMPOSE_PROFILES=local"
      db_url="postgresql+asyncpg://agent:agent@db:5432/agent"
    fi
    origins="$(env_get FRONTEND_ORIGINS <<<"$remote_env")"; [ -n "$origins" ] || origins="$(ask "FRONTEND_ORIGINS (comma-separated addresses you open the app at)" "http://localhost:3000,http://127.0.0.1:3000")"
    subject="$(env_get VAPID_SUBJECT <<<"$remote_env")"; [ -n "$subject" ] || subject="$(ask "VAPID_SUBJECT (mailto:you@example.com)" "mailto:admin@localhost")"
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
      printf 'IMAGE_NS=%s\n' "${ns:-lgtm-bot}"
      printf 'IMAGE_TAG=%s\n' "$tag"
    } >"$envfile"
    if [ "$DRY_RUN" = 1 ]; then printf '   [dry-run] (write %s/.env with API_KEY, SECRET_KEY, DATABASE_URL, FRONTEND_ORIGINS, VAPID_*, IMAGE_TAG)\n' "$dir"
    else
      ssh "${SSH_OPTS[@]}" "$REMOTE_USER@$REMOTE_HOST" "umask 077 && cat > '$dir/.env'" <"$envfile"
    fi
    rm -f "$envfile"
    warn "The .env lives only on the VPS. Back it up: SECRET_KEY decrypts provider keys stored in the database."
  else
    log "Updating IMAGE_TAG in $dir/.env"
    rsh "sed -i '/^IMAGE_TAG=/d' '$dir/.env' && printf 'IMAGE_TAG=%s\n' '$tag' >> '$dir/.env'"
  fi

  if [ "$REGISTRY_MODE" != 1 ]; then
    log "Shipping images to $REMOTE_HOST"
    if [ "$DRY_RUN" = 1 ]; then
      printf '   [dry-run] docker save lgtm-bot-back:%s lgtm-bot-front:%s | ssh %s@%s docker load\n' "$tag" "$tag" "$REMOTE_USER" "$REMOTE_HOST"
    else
      docker save "lgtm-bot-back:$tag" "lgtm-bot-front:$tag" | ssh "${SSH_OPTS[@]}" "$REMOTE_USER@$REMOTE_HOST" "docker load"
    fi
    log "Starting the stack on the VPS (up -d, never down)"
    rsh "cd '$dir' && IMAGE_NS='$ns' IMAGE_TAG='$tag' docker compose up -d --remove-orphans"
  else
    # The VPS pulls the images the CI built. IMAGE_NS/IMAGE_TAG in .env select them.
    log "Setting IMAGE_NS/IMAGE_TAG in $dir/.env"
    rsh "sed -i '/^IMAGE_NS=/d; /^IMAGE_TAG=/d' '$dir/.env' && printf 'IMAGE_NS=%s\nIMAGE_TAG=%s\n' '${ns}' '${tag}' >> '$dir/.env'"
    log "Pulling images and starting the stack on the VPS"
    rsh "cd '$dir' && docker compose pull back front && IMAGE_NS='$ns' IMAGE_TAG='$tag' docker compose up -d --remove-orphans"
  fi

  log "Pruning old lgtm-bot images (only lgtm-bot-*, keeping the last 2)"
  rsh "docker images --format '{{.Repository}}:{{.Tag}}' 'lgtm-bot-back' 'lgtm-bot-front' | grep -v ':$tag$' | sort -t: -k2 | head -n -2 | xargs -r docker rmi 2>/dev/null || true"
  if [ "$REGISTRY_MODE" = 1 ]; then
    rsh "docker images --format '{{.Repository}}:{{.Tag}}' '${ns}-back' '${ns}-front' | grep -v ':$tag$' | sort -t: -k2 | head -n -2 | xargs -r docker rmi 2>/dev/null || true"
  fi

  log "Done: lgtm-bot $tag is running on $REMOTE_HOST in $dir"
}

# ---------- menu ----------

# ---------- main ----------

parse_args() {
  while [ $# -gt 0 ]; do
    case "$1" in
      -h|--host) REMOTE_HOST="${2:?}"; shift 2;;
      -u|--user) REMOTE_USER="${2:?}"; shift 2;;
      -k|--key)  SSH_KEY="${2:?}"; shift 2;;
      -d|--dir)  REMOTE_DIR="${2:?}"; shift 2;;
      --registry) REGISTRY_MODE=1; shift;;
      --image-ns) IMAGE_NS="${2:?}"; shift 2;;
      --tag) IMAGE_TAG="${2:?}"; shift 2;;
      --dry-run) DRY_RUN=1; shift;;
      --no-build) NO_BUILD=1; shift;;
      -y|--yes) FORCE_YES=1; shift;;
      --help) usage; exit 0;;
      agent) shift;;
      *) die "unknown argument: $1 (try --help)";;
    esac
  done
}

main() {
  parse_args "$@"
  need ssh; need scp
  if [ "$REGISTRY_MODE" != 1 ]; then need docker; docker compose version >/dev/null 2>&1 || die "docker compose plugin is required"; fi

  find_repo || clone_repo
  log "Repo: $REPO_DIR"

  if [ -z "$REMOTE_HOST" ]; then
    if [ -f "$CACHE_FILE" ]; then
      # shellcheck disable=SC1090
      . "$CACHE_FILE" || true
      REMOTE_HOST="${VPS_HOST:-}"
    fi
    pick_host
  fi
  pick_key
  ssh_opts
  [ -n "$REMOTE_DIR" ] || REMOTE_DIR="$(ask "Directory on the VPS" "$REMOTE_ROOT_DEFAULT")"
  if [ -z "${REMOTE_USER:-}" ]; then REMOTE_USER="$(id -un)"; fi

  echo
  log "Target: $REMOTE_USER@$REMOTE_HOST  dir: $REMOTE_DIR"
  confirm "Proceed?" || die "aborted"

  agent_ship_and_up

  if [ "$DRY_RUN" != 1 ]; then
    mkdir -p "$(dirname "$CACHE_FILE")" 2>/dev/null || true
    printf 'VPS_HOST=%q\n' "$REMOTE_HOST" >"$CACHE_FILE" 2>/dev/null || true
  fi
}

main "$@"
