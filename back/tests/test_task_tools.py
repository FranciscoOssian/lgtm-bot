"""The agent can list, edit and delete scheduled tasks from the chat (no DB: SessionLocal is faked)."""
import asyncio
from types import SimpleNamespace

from app.agent import category
from app.tools import builtin


class FakeSession:
    def __init__(self, store): self.store = store
    async def __aenter__(self): return self
    async def __aexit__(self, *a): return False
    async def get(self, cls, id): return self.store.get(id)
    async def delete(self, obj): self.store.pop(obj.id, None)
    async def commit(self): pass


def _task(**kw):
    t = SimpleNamespace(id="t1", title="Jobs", prompt="find jobs", trigger_type="cron", cron="0 9 * * 1-5", interval_seconds=None, run_at=None,
                        timezone="UTC", enabled=True, next_run_at=None)
    t.__dict__.update(kw)
    return t


def test_update_and_delete(monkeypatch):
    store = {"t1": _task()}
    monkeypatch.setattr(builtin, "SessionLocal", lambda: FakeSession(store))
    import app.scheduler as sch
    monkeypatch.setattr(sch, "compute_next", lambda t: "NEXT")
    ctx = SimpleNamespace(tz="America/Fortaleza")
    out = asyncio.run(builtin.update_task({"id": "t1", "cron": "30 8 * * 1-5", "enabled": True}, ctx))
    assert store["t1"].cron == "30 8 * * 1-5" and store["t1"].timezone == "America/Fortaleza" and "updated" in out
    asyncio.run(builtin.update_task({"id": "t1", "enabled": False}, ctx))
    assert store["t1"].next_run_at is None
    assert "deleted" in asyncio.run(builtin.delete_task({"id": "t1"}, ctx)) and "t1" not in store


def test_task_tools_follow_the_schedule_rule():
    tools = {t.name: t for t in builtin.BUILTIN}
    assert category(tools["update_task"]) == "schedule" and category(tools["delete_task"]) == "schedule"
    assert category(tools["list_tasks"]) is None  # reading your own task list needs no approval


def test_draft_chat_sees_only_task_tools():
    from app.agent import TASK_TOOLS, visible_tools
    rc = SimpleNamespace(tctx=SimpleNamespace(active_servers=[], mcp_servers={}), rules={"schedule": "ask"}, only_tools=TASK_TOOLS)
    assert set(visible_tools(rc)) == set(TASK_TOOLS)


def test_draft_system_prompt_is_small_and_has_no_memory():
    from app.agent import build_system
    conv = SimpleNamespace(kind="draft", summary="SECRET SUMMARY", todos=[])
    out = asyncio.run(build_system(None, conv, "every weekday find jobs", {"schedule": "ask"}, {}, None, "America/Fortaleza"))
    assert "SECRET SUMMARY" not in out and "relevant_memories" not in out and len(out) < 2000


def test_end_call_only_exists_on_a_call():
    from app.agent import visible_tools
    base = dict(tctx=SimpleNamespace(active_servers=[], mcp_servers={}), rules={}, only_tools=None)
    assert "end_call" not in visible_tools(SimpleNamespace(**base, call=False))
    assert "end_call" in visible_tools(SimpleNamespace(**base, call=True))


def test_end_call_emits_call_end():
    events = []
    async def emit(e): events.append(e)
    asyncio.run(builtin.end_call({"reason": "user said yes"}, SimpleNamespace(emit=emit)))
    assert events == [{"type": "call_end", "reason": "user said yes"}]
