"""The active Workspace: what keeps one context's chats, memory, files, tasks and notifications out of another's.

It lives in a context variable. HTTP requests set it from the X-Workspace-Id header; runs and tasks set it from the
row they act on; asyncio tasks inherit it from whoever created them. Keys, models, connectors and settings are shared.
"""
from contextvars import ContextVar

DEFAULT = "default"
_current: ContextVar[str] = ContextVar("workspace", default=DEFAULT)


def current() -> str:
    return _current.get()


def use(workspace_id: str | None) -> None:
    _current.set(workspace_id or DEFAULT)


def scoped(model):
    """SQL condition: rows of the active Workspace."""
    return model.workspace_id == current()


async def get_scoped(session, model, id_):
    """session.get() that does not see other Workspaces."""
    row = await session.get(model, id_)
    return row if row is not None and row.workspace_id == current() else None
