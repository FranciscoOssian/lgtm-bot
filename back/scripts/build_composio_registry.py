#!/usr/bin/env python3
"""Generate the local Composio catalog snapshot (lgtm-bot.composio-registry/v1).

The Composio provider reads this file as its catalog source (search, categories, cards) instead of calling the
Composio API on every query. Run it with COMPOSIO_API_KEY set (from the environment or the repo-root .env):

    cd back && python scripts/build_composio_registry.py

It writes back/data/composio-registry.json locally (in Docker: /app/data/composio-registry.json). The file is a cache: the
runtime never rebuilds it while it exists; if it is missing, the backend builds it once on first use and saves it.
"""
import argparse
import asyncio
import os
import sys
from pathlib import Path

BACK = Path(__file__).resolve().parent.parent
ROOT = BACK.parent
sys.path.insert(0, str(BACK))


def _load_env_key() -> None:
    if os.environ.get("COMPOSIO_API_KEY"):
        return
    env = ROOT / ".env"
    if not env.is_file():
        return
    try:
        for line in env.read_text("utf-8").splitlines():
            line = line.strip()
            if line.startswith("COMPOSIO_API_KEY="):
                os.environ["COMPOSIO_API_KEY"] = line.split("=", 1)[1].strip().strip('"').strip("'")
                break
    except OSError:
        pass


def main() -> None:
    ap = argparse.ArgumentParser(description="Build the Composio catalog snapshot JSON")
    ap.add_argument("--output", default=None, help="output path (default: back/data/composio-registry.json; /app/data/composio-registry.json in Docker)")
    args = ap.parse_args()
    _load_env_key()
    if not os.environ.get("COMPOSIO_API_KEY"):
        sys.exit("COMPOSIO_API_KEY is not set (export it or add it to .env)")
    from app.integrations import composio
    path = Path(args.output).expanduser().resolve() if args.output else composio.SNAPSHOT_FILE
    snap = asyncio.run(composio.build_and_save_snapshot(path))
    print(f"wrote {len(snap['entries'])} toolkits / {len(snap['categories'])} categories to {path}")


if __name__ == "__main__":
    main()
