"""Runtime hand-off between the scheduler and the agent without a module-level import.

The scheduler must not import app.agent at module level: agent -> tools.builtin -> schedule is a top-level chain and
an import back would close the cycle. The entry points that own the agent runtime (main.py for the embedded worker,
worker.py for the standalone one) fill `start_run` once at import time; scheduler.run_task resolves it through here.

`start_run` is a forwarding function, not a captured function object: replacing `app.agent.start_run` (e.g. in tests)
keeps working after the hand-off.
"""
from typing import Any

_start_run: Any = None


def bind(start_run) -> None:
    global _start_run
    _start_run = start_run


async def start_run(*args, **kwargs):
    if _start_run is None:
        raise RuntimeError("agent runtime not bound: import app.agent (or app.main) before running tasks")
    return await _start_run(*args, **kwargs)
