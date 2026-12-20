"""The app must start: run the real lifespan (DB init, warnings, background tasks) against the configured database, if one is reachable."""
import asyncio
import inspect
import os

import pytest

from app import main


def test_lifespan_shapes():
    assert inspect.iscoroutinefunction(main._warn_unreadable_keys)          # a plain coroutine, not a context manager
    assert hasattr(main.lifespan(main.app), "__aenter__")                    # the lifespan IS a context manager


@pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs a database (set DATABASE_URL)")
def test_lifespan_runs():
    async def go():
        async with main.lifespan(main.app):
            pass
    asyncio.run(go())
