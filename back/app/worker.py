"""Standalone worker: `python -m app.worker` (use with EMBEDDED_WORKER=false for a fully independent process)."""
import asyncio
from .db import init_db
from .scheduler import run_worker

if __name__ == "__main__":
    async def main():
        await init_db()
        await run_worker()
    asyncio.run(main())
