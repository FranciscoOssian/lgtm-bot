#!/usr/bin/env bash
# deploy.sh — build lgtm-bot here, send images + .env to the VM, restart the stack there.
#   ./deploy/deploy.sh INSTANCE [-z ZONE] [-u USER]
set -euo pipefail

ZONE="" USER_NAME="" INSTANCE=""
while [ $# -gt 0 ]; do
  case "$1" in
    -z) ZONE="$2"; shift 2;;
    -u) USER_NAME="$2"; shift 2;;
    -h|--help) sed -n '2,3p' "$0"; exit 0;;
    *) INSTANCE="$1"; shift;;
  esac
done

die() { echo "error: $*" >&2; exit 1; }
log() { echo "==> $*"; }
command -v gcloud >/dev/null || die "gcloud is not installed"
command -v docker >/dev/null || die "docker is not installed"
[ -n "$INSTANCE" ] || die "pass the instance name"

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
[ -f "$REPO/docker-compose.yml" ] || die "run this from the lgtm-bot checkout"
[ -f "$REPO/.env" ] || die "no .env in $REPO (run ./setup.sh first)"
[ -n "$ZONE" ] || ZONE="$(gcloud compute instances list --filter="name=($INSTANCE)" --format='value(zone.basename())' | head -n1)"
[ -n "$ZONE" ] || die "instance $INSTANCE not found (or pass -z)"

TARGET="${USER_NAME:+$USER_NAME@}$INSTANCE"
vm() { gcloud compute ssh "$TARGET" --zone "$ZONE" --command "$1"; }

TAG="$(git -C "$REPO" rev-parse --short=7 HEAD)"
[ -z "$(git -C "$REPO" status --porcelain)" ] || TAG="$TAG-dirty"
export IMAGE_TAG="$TAG"

log "Building $TAG"
docker compose -f "$REPO/docker-compose.yml" build back front

log "Packing images + .env"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
docker save "lgtm-bot-back:$TAG" "lgtm-bot-front:$TAG" | gzip > "$WORK/images.tar.gz"
cp "$REPO/docker-compose.yml" "$WORK/docker-compose.yml"
# the local .env as is, plus the tag that was just built
{ grep -v -E '^(IMAGE_TAG|COMPOSE_PROFILES)=' "$REPO/.env" || true; echo "IMAGE_TAG=$TAG"; } > "$WORK/.env"
tar -czf "$WORK/lgtm-bot-$TAG.tar.gz" -C "$WORK" images.tar.gz docker-compose.yml .env

log "Sending to $INSTANCE:~/lgtm-bot"
vm "mkdir -p ~/lgtm-bot"
gcloud compute scp "$WORK/lgtm-bot-$TAG.tar.gz" "$TARGET:lgtm-bot/lgtm-bot-$TAG.tar.gz" --zone "$ZONE"

log "Unpacking"
vm "cd ~/lgtm-bot && tar -xzf lgtm-bot-$TAG.tar.gz"

log "Stopping the stack"
vm "cd ~/lgtm-bot && docker compose down"

log "Loading images"
vm "cd ~/lgtm-bot && docker load < images.tar.gz"

log "Starting"
vm "cd ~/lgtm-bot && docker compose up -d --no-build"

log "Cleaning up old images"
vm "docker images lgtm-bot-back --format '{{.Tag}}' | grep -vx '$TAG' | tail -n +2 | xargs -r -I{} docker rmi lgtm-bot-back:{} >/dev/null 2>&1 || true"
vm "docker images lgtm-bot-front --format '{{.Tag}}' | grep -vx '$TAG' | tail -n +2 | xargs -r -I{} docker rmi lgtm-bot-front:{} >/dev/null 2>&1 || true"
vm "docker image prune -f >/dev/null; rm -f ~/lgtm-bot/lgtm-bot-$TAG.tar.gz"
