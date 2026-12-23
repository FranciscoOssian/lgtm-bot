"""Parent/child interruption (phase 3, unit 02): urgent messages, abort/redo, tool cancellation, approval withdrawal."""
import asyncio
import os
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app import agent, mailbox
from app.db import SessionLocal, engine, init_db
from app.models import AgentMessage, Conversation, uid
from app.tools.base import Tool, ToolContext

NEEDS_DB = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs a database (set DATABASE_URL)")


async def _noop(*_a, **_k):
    return None


def _run_db(fn):
    async def go():
        await engine.dispose(close=False)  # drop connections left by another test's event loop
        await init_db()
        try:
            return await fn()
        finally:
            await engine.dispose()

    return asyncio.run(go())


def _reset_manager():
    agent.MANAGER.runs.clear()
    agent.MANAGER.by_conv.clear()
    agent.MANAGER.session_allow.clear()
    agent.MANAGER.locks.clear()
    agent.MANAGER.pair_messages.clear()


# ------------------------------------------------------------------ call_model abort/redo harness

class _Store:
    def __init__(self):
        self.msgs = {}
        self.counter = 0


class _StoreSession:
    def __init__(self, store):
        self.store = store

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    def add(self, m):
        self.store.counter += 1
        m.id = f"m{self.store.counter}"
        self.store.msgs[m.id] = m

    async def delete(self, m):
        self.store.msgs.pop(getattr(m, "id", None), None)

    async def commit(self):
        pass

    async def execute(self, q):
        params = q.compile().params
        mid = next((v for v in params.values() if isinstance(v, str)), None)
        store = self.store

        class R:
            def scalar_one_or_none(self):
                return store.msgs.get(mid)

            def scalar_one(self):
                return store.msgs.get(mid)
        return R()


def _call_model_setup(monkeypatch, *, kind="agent", stream_fn, tools=None):
    store = _Store()
    usages = []
    run = agent.Run("conv-i", headless=True)
    events = []

    async def emit(ev):
        events.append(ev)

    run.emit = emit

    async def fake_deliver(_cid):
        run.urgent.clear()
        return []

    async def fake_usage(mc, prov, purpose, usage, duration_ms, conv_id=None, task_run_id=None):
        usages.append((purpose, usage))
        return {"input": usage.get("input", 0), "output": usage.get("output", 0), "cached": usage.get("cached", 0),
                "cost": 0.0, "duration_ms": duration_ms}

    monkeypatch.setattr(agent, "SessionLocal", lambda: _StoreSession(store))
    monkeypatch.setattr(agent, "record_usage", fake_usage)
    monkeypatch.setattr(agent, "emit_event", _noop)
    monkeypatch.setattr(agent.mailbox, "deliver", fake_deliver)
    monkeypatch.setattr(agent, "stream_chat", stream_fn)
    monkeypatch.setattr(agent, "visible_tools", lambda _rc: {t.name: t for t in (tools or [])})
    rc = SimpleNamespace(run=run, conv_id="conv-i", rules={}, model_cfg=SimpleNamespace(label="m"), provider=SimpleNamespace(), spec=None,
                         system=[{"text": "SYS-PROMPT", "cache": True}, {"text": "volatile", "cache": False}],
                         tctx=SimpleNamespace(active_tools=set(), mcp_servers={}, kind=kind), max_iter=10, token_budget=100_000,
                         deadline=9e18, task_run_id=None, msg_ids={}, only_tools=None, call=False, history_budget=0,
                         history=[], conv=None, compacted=0, compact_failed=0, tz="UTC")
    state = {"history": [{"role": "user", "text": "hello"}], "pending": [], "iterations": 2, "tokens": 10, "stop": None}
    return rc, state, run, store, usages, events


def _read_tool():
    return Tool("read_file", "read a file", {"type": "object", "properties": {"path": {"type": "string"}}}, _noop, "read")


def test_aborted_generation_redoes_without_counting_an_iteration_and_records_estimate(monkeypatch):
    async def fake_stream(spec, system, messages, tools):
        yield {"type": "text", "delta": "partial"}
        run.urgent.set()
        yield {"type": "text", "delta": "late"}

    tool = _read_tool()
    rc, state, run, store, usages, _events = _call_model_setup(monkeypatch, stream_fn=fake_stream, tools=[tool])
    out = asyncio.run(agent.call_model(state, {"configurable": {"rc": rc}}))
    assert out["redo"] is True and out["pending"] == [] and out["iterations"] == 2
    assert out["history"] == state["history"], "the aborted assistant turn is not kept"
    assert run.aborts == 1
    assert store.msgs == {}, "the assistant row is deleted"
    assert len(usages) == 1 and usages[0][0] == "chat_aborted"
    system_text = "SYS-PROMPT\nvolatile"
    tool_defs = [tool.public()]
    expected_in = sum(agent.est_tokens(m) for m in state["history"]) + agent.est_tokens({"text": system_text, "tool_calls": tool_defs})
    expected_out = agent.est_tokens({"text": "partial", "reasoning": "", "tool_calls": []})
    assert usages[0][1]["input"] == expected_in, "input estimate includes history + system prompt + tool schemas"
    assert usages[0][1]["output"] == expected_out
    assert out["tokens"] == state["tokens"] + expected_in + expected_out


def test_aborted_generation_uses_provider_usage_when_it_arrived(monkeypatch):
    async def fake_stream(spec, system, messages, tools):
        yield {"type": "usage", "input": 50, "output": 5, "cached": 0}
        yield {"type": "text", "delta": "partial"}
        run.urgent.set()
        yield {"type": "text", "delta": "late"}

    rc, state, run, _store, usages, _events = _call_model_setup(monkeypatch, stream_fn=fake_stream, tools=[_read_tool()])
    out = asyncio.run(agent.call_model(state, {"configurable": {"rc": rc}}))
    assert out["redo"] is True and run.aborts == 1
    assert usages[0][0] == "chat_aborted" and usages[0][1]["input"] == 50 and usages[0][1]["output"] == 5
    assert out["tokens"] == state["tokens"] + 50 + 5


def test_fourth_urgent_message_does_not_abort_again(monkeypatch):
    async def fake_stream(spec, system, messages, tools):
        yield {"type": "text", "delta": "partial"}
        run.urgent.set()
        yield {"type": "text", "delta": "late"}

    rc, state, run, store, usages, _events = _call_model_setup(monkeypatch, stream_fn=fake_stream, tools=[_read_tool()])
    for _ in range(3):
        out = asyncio.run(agent.call_model(state, {"configurable": {"rc": rc}}))
        assert out["redo"] is True and run.aborts <= 3
    assert run.aborts == 3
    out = asyncio.run(agent.call_model(state, {"configurable": {"rc": rc}}))
    assert out.get("redo") is False and "stop" not in out
    assert out["iterations"] == state["iterations"] + 1
    assert run.aborts == 3
    assert usages[-1][0] == "chat" and all(p == "chat_aborted" for p, _ in usages[:-1])
    assert len(store.msgs) == 1, "the non-aborted round keeps its assistant row"


def test_table_generating_text_root_from_parent_or_user_waits(monkeypatch):
    async def fake_stream(spec, system, messages, tools):
        yield {"type": "text", "delta": "partial"}
        run.urgent.set()
        yield {"type": "text", "delta": "more"}

    rc, state, run, store, usages, _events = _call_model_setup(monkeypatch, kind="chat", stream_fn=fake_stream)
    out = asyncio.run(agent.call_model(state, {"configurable": {"rc": rc}}))
    assert out.get("redo") is False and out["iterations"] == state["iterations"] + 1
    assert run.aborts == 0 and usages[0][0] == "chat"
    assert len(store.msgs) == 1


def test_table_generating_text_from_child_waits(monkeypatch):
    async def fake_stream(spec, system, messages, tools):
        yield {"type": "text", "delta": "done"}

    rc, state, run, store, usages, _events = _call_model_setup(monkeypatch, kind="agent", stream_fn=fake_stream)
    out = asyncio.run(agent.call_model(state, {"configurable": {"rc": rc}}))
    assert out.get("redo") is False and out["iterations"] == state["iterations"] + 1
    assert run.aborts == 0 and usages[0][0] == "chat"
    assert len(store.msgs) == 1


# ------------------------------------------------------------------ run_tools interruption harness

class _ToolHarness:
    def __init__(self, monkeypatch, tmp_path, *, tools, rules=None, kind="agent"):
        self.ctx = ToolContext("conv-tools", tmp_path, _noop, kind=kind)
        self.run = agent.Run("conv-tools", headless=False)
        self.run.emit = self.emit
        self.events = []
        self.conv_events = []
        self.monkeypatch = monkeypatch
        self.rc = SimpleNamespace(run=self.run, conv_id="conv-tools", rules=rules or {}, tctx=self.ctx, headless=False,
                                  task_run_id=None, only_tools=None, call=False, conv=SimpleNamespace(title="Worker"))
        monkeypatch.setattr(agent, "SessionLocal", lambda: _ToolSession())
        monkeypatch.setattr(agent, "emit_event", self._emit_event)
        monkeypatch.setattr(agent, "visible_tools", lambda _rc: {t.name: t for t in tools})
        monkeypatch.setattr(agent, "get_settings", lambda: SimpleNamespace(tool_timeout_s=60, tool_output_limit=20_000))
        monkeypatch.setattr(agent, "push_notification", lambda *a, **k: None)
        agent.MANAGER.session_allow.pop(self.ctx.conversation_id, None)

    async def emit(self, ev):
        self.events.append(ev)

    async def _emit_event(self, *a):
        self.conv_events.append(a)

    def state(self, calls):
        for i, c in enumerate(calls):
            c.setdefault("id", f"c{i}")
            c.setdefault("status", "pending")
        last = {"role": "assistant", "tool_calls": calls, "_msg_id": "m1"}
        return {"history": [last], "pending": calls, "iterations": 1, "tokens": 0, "stop": None}, calls


class _ToolSession:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    def add(self, _m):
        pass

    async def commit(self):
        pass

    async def get(self, _cls, _id):
        return None

    async def execute(self, _q):
        class R:
            def scalar_one(self):
                return SimpleNamespace(id="m1", tool_calls=[], usage={})
        return R()


def _tool(name, access, handler):
    return Tool(name, "test tool", {"type": "object", "properties": {}}, handler, access, "builtin", None)


def test_table_read_tool_from_parent_or_user_is_cancelled_and_remaining_calls_are_skipped(monkeypatch, tmp_path):
    started = asyncio.Event()
    ran_second = []

    async def slow_read(_a, _c):
        started.set()
        await asyncio.sleep(30)
        return "late"

    async def second(_a, _c):
        ran_second.append(1)
        return "should not run"

    h = _ToolHarness(monkeypatch, tmp_path, tools=[_tool("read_file", "read", slow_read), _tool("list_dir", "read", second)])
    calls = [{"id": "c1", "name": "read_file", "args": {}}, {"id": "c2", "name": "list_dir", "args": {}}]
    state, calls = h.state(calls)

    async def go():
        task = asyncio.create_task(agent.run_tools(state, {"configurable": {"rc": h.rc}}))
        await asyncio.wait_for(started.wait(), 5)
        h.run.urgent.set()
        out = await asyncio.wait_for(task, 5)
        return out

    out = asyncio.run(go())
    assert calls[0]["result"] == "interrupted by new information; call again if still needed" and calls[0]["is_error"] is False
    assert calls[0]["status"] == "done"
    assert calls[1]["result"] == "skipped: new information arrived; decide again" and calls[1]["is_error"] is False
    assert calls[1]["status"] == "done"
    assert ran_second == []
    assert out["stop"] is None
    assert {e["id"] for e in h.events if e["type"] == "tool_result"} == {"c1", "c2"}, "every tool call has a result afterwards"


@pytest.mark.parametrize("access", ["write", "exec", "internal"])
def test_table_write_exec_internal_from_parent_or_user_finishes(monkeypatch, tmp_path, access):
    started, release = asyncio.Event(), asyncio.Event()

    async def handler(_a, _c):
        started.set()
        await release.wait()
        return "finished"

    h = _ToolHarness(monkeypatch, tmp_path, tools=[_tool("slow_tool", access, handler)], rules={"commands": "allow"})
    state, calls = h.state([{"id": "c1", "name": "slow_tool", "args": {}}])

    async def go():
        task = asyncio.create_task(agent.run_tools(state, {"configurable": {"rc": h.rc}}))
        await asyncio.wait_for(started.wait(), 5)
        h.run.urgent.set()
        await asyncio.sleep(0.05)
        assert not task.done(), "write/exec/internal must be allowed to finish"
        release.set()
        return await asyncio.wait_for(task, 5)

    out = asyncio.run(go())
    assert calls[0]["result"] == "finished" and calls[0]["is_error"] is False and calls[0]["status"] == "done"
    assert out["stop"] is None


def test_table_approval_from_parent_or_user_is_withdrawn(monkeypatch, tmp_path):
    agent.PENDING.clear()
    ran = []

    async def handler(_a, _c):
        ran.append(1)
        return "should not run"

    h = _ToolHarness(monkeypatch, tmp_path, tools=[_tool("write_file", "write", handler)], rules={"files_write": "ask"})
    state, calls = h.state([{"id": "c1", "name": "write_file", "args": {"path": "a", "content": "x"}}])

    async def go():
        task = asyncio.create_task(agent.run_tools(state, {"configurable": {"rc": h.rc}}))
        for _ in range(200):
            if "c1" in agent.PENDING:
                break
            await asyncio.sleep(0.01)
        assert "c1" in agent.PENDING and "c1" in h.run.approvals
        h.run.urgent.set()
        out = await asyncio.wait_for(task, 5)
        return out

    try:
        out = asyncio.run(go())
    finally:
        agent.PENDING.clear()
    assert calls[0]["result"] == "withdrawn: new information arrived" and calls[0]["is_error"] is False
    assert calls[0]["status"] == "done"
    assert "denied" not in calls[0]["result"]
    assert ran == []
    assert "c1" not in agent.PENDING and "c1" not in h.run.approvals
    assert out["stop"] is None
    assert any(a[2] == "approval" and a[3]["verdict"] == "withdrawn" for a in h.conv_events)


def test_table_read_tool_from_child_waits_and_finishes(monkeypatch, tmp_path):
    async def handler(_a, _c):
        await asyncio.sleep(0.01)
        return "read ok"

    h = _ToolHarness(monkeypatch, tmp_path, tools=[_tool("read_file", "read", handler)])
    state, calls = h.state([{"id": "c1", "name": "read_file", "args": {}}])
    asyncio.run(agent.run_tools(state, {"configurable": {"rc": h.rc}}))
    assert calls[0]["result"] == "read ok" and calls[0]["is_error"] is False


@pytest.mark.parametrize("access", ["write", "exec", "internal"])
def test_table_write_exec_internal_from_child_waits(monkeypatch, tmp_path, access):
    async def handler(_a, _c):
        return "ok"

    h = _ToolHarness(monkeypatch, tmp_path, tools=[_tool("slow_tool", access, handler)], rules={"commands": "allow"})
    state, calls = h.state([{"id": "c1", "name": "slow_tool", "args": {}}])
    asyncio.run(agent.run_tools(state, {"configurable": {"rc": h.rc}}))
    assert calls[0]["result"] == "ok" and calls[0]["is_error"] is False


def test_table_approval_from_child_waits_for_the_answer(monkeypatch, tmp_path):
    agent.PENDING.clear()

    async def handler(_a, _c):
        return "ran after approval"

    h = _ToolHarness(monkeypatch, tmp_path, tools=[_tool("write_file", "write", handler)], rules={"files_write": "ask"})
    state, calls = h.state([{"id": "c1", "name": "write_file", "args": {"path": "a", "content": "x"}}])

    async def go():
        task = asyncio.create_task(agent.run_tools(state, {"configurable": {"rc": h.rc}}))
        for _ in range(200):
            if "c1" in agent.PENDING:
                break
            await asyncio.sleep(0.01)
        await asyncio.sleep(0.02)
        assert not task.done(), "an approval wait must keep waiting without urgent"
        h.run.approvals["c1"].set_result("allow")
        return await asyncio.wait_for(task, 5)

    try:
        asyncio.run(go())
    finally:
        agent.PENDING.clear()
    assert calls[0]["result"] == "ran after approval" and calls[0]["is_error"] is False


# ------------------------------------------------------------------ mailbox urgent signal (DB)

@NEEDS_DB
def test_mailbox_post_from_parent_sets_urgent_and_child_or_user_does_not():
    _reset_manager()

    async def scenario():
        root, child, grand = f"root-{uid()}", f"child-{uid()}", f"grand-{uid()}"
        async with SessionLocal() as s:
            s.add(Conversation(id=root, kind="chat", title="Root"))
            s.add(Conversation(id=child, kind="agent", title="Child", parent_id=root, root_id=root, depth=1, agent_status="running"))
            s.add(Conversation(id=grand, kind="agent", title="Grand", parent_id=child, root_id=root, depth=2, agent_status="running"))
            await s.commit()
        run_root, run_child = agent.Run(root, False), agent.Run(child, True)
        agent.MANAGER.runs[run_root.id], agent.MANAGER.by_conv[root] = run_root, run_root.id
        agent.MANAGER.runs[run_child.id], agent.MANAGER.by_conv[child] = run_child, run_child.id

        await mailbox.post(child, "from parent", from_id=root)
        assert run_child.urgent.is_set()
        run_child.urgent.clear()

        await mailbox.post(child, "a question", from_id=root, kind="question")
        assert not run_child.urgent.is_set(), "a question from the parent never sets urgent"

        await mailbox.post(root, "from child", from_id=child)
        assert not run_root.urgent.is_set(), "a message from a child never sets urgent"

        await mailbox.post(root, "from user")
        assert not run_root.urgent.is_set(), "user messages do not set urgent"

        await mailbox.post(grand, "from grandparent", from_id=root)
        assert not agent.MANAGER.active(grand), "no active run for grand; nothing to set"

        async with SessionLocal() as s:
            rows = (await s.execute(select(AgentMessage).where(AgentMessage.to_id == root).order_by(AgentMessage.seq))).scalars().all()
            assert {r.text for r in rows} == {"from child", "from user"}

    _run_db(scenario)
    _reset_manager()


@NEEDS_DB
def test_mailbox_deliver_clears_urgent_before_reading_rows():
    _reset_manager()

    async def scenario():
        cid = f"conv-{uid()}"
        async with SessionLocal() as s:
            s.add(Conversation(id=cid, kind="agent", title="Child", parent_id="root", root_id="root", depth=1, agent_status="running"))
            await s.commit()
        run = agent.Run(cid, True)
        agent.MANAGER.runs[run.id], agent.MANAGER.by_conv[cid] = run, run.id
        run.urgent.set()
        await mailbox.post(cid, "queued")
        delivered = await mailbox.deliver(cid)
        assert not run.urgent.is_set()
        assert len(delivered) == 1 and "queued" in delivered[0]["text"]

    _run_db(scenario)
    _reset_manager()


def test_next_redo_returns_to_call_model():
    assert agent._next({"redo": True, "pending": [], "stop": None}) == "call_model"
    assert agent._next({"redo": False, "pending": [{"id": "c"}], "stop": None}) == "run_tools"
    assert agent._next({"redo": False, "pending": [], "stop": None}) == agent.END
