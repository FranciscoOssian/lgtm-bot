"""Standalone worker: `python -m app.worker` (use with EMBEDDED_WORKER=false for a fully independent process)."""
import asyncio

from . import agent  # noqa: F401 - registers the agent runtime with app.runtime (scheduler imports no agent at top)
from .db import init_db
from .scheduler import run_worker

if __name__ == "__main__":
    async def main():
        await init_db()
        await run_worker()
    asyncio.run(main())
