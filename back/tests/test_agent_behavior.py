"""Behavior contract of the agent harness (no DB): decide(), run_tools() and call_model() limits.

These are the rules the product depends on and that a refactor of agent.py can silently break:
- decide(): per-tool policy > category rule > session approval (which only softens 'ask').
- run_tools(): unknown tool, deny, ask + approval verdicts (allow / allow_session / deny), ask_user interactive and
  headless, cancellation before and during a call, ToolError vs unexpected exception vs timeout, tool_result events.
- call_model(): max_iterations, token budget, deadline and cancellation stop the loop before calling the model.
"""
import asyncio
import time
from types import SimpleNamespace

import pytest

from app import agent
from app.tools.base import Tool, ToolContext, ToolError


def _tool(name: str, access: str = "read", source: str = "builtin", policy: str | None = None, handler=None) -> Tool:
    async def default(_a, _c):
        return "ok"
    return Tool(name, "test tool", {"type": "object", "properties": {}}, handler or default, access, source, policy)


# ------------------------------------------------------------------ decide(): allow | ask | deny

def test_decide_category_defaults_and_rules():
    assert agent.decide(_tool("read_file"), {}, set()) == "allow"  # files_read default
    assert agent.decide(_tool("bash", "exec"), {}, set()) == "ask"  # commands default
    assert agent.decide(_tool("web_fetch"), {}, set()) == "allow"  # web default
    assert agent.decide(_tool("todo_write", "internal"), {}, set()) == "allow"  # internal never asks
    assert agent.decide(_tool("bash", "exec"), {"commands": "allow"}, set()) == "allow"
    assert agent.decide(_tool("read_file"), {"files_read": "block"}, set()) == "deny"
    assert agent.decide(_tool("read_file"), {"files_read": "ask"}, set()) == "ask"


def test_decide_session_allow_only_softens_ask():
    bash = _tool("bash", "exec")
    assert agent.decide(bash, {"commands": "ask"}, {"bash"}) == "allow"
    assert agent.decide(bash, {"commands": "block"}, {"bash"}) == "deny", "a session approval must never override block"


def test_decide_per_tool_policy_wins():
    assert agent.decide(_tool("mcp__x__do", "exec", "mcp:x", policy="allow"), {"connectors_write": "block"}, set()) == "allow"
    assert agent.decide(_tool("mcp__x__do", "exec", "mcp:x", policy="ask"), {"connectors_write": "allow"}, {"mcp__x__do"}) == "ask"
    assert agent.decide(_tool("mcp__x__do", "read", "mcp:x", policy="deny"), {"connectors_read": "allow"}, set()) == "deny"


def test_decide_mcp_tools_map_to_connector_categories():
    assert agent.decide(_tool("mcp__s__read", "read", "mcp:s"), {}, set()) == "allow"  # connectors_read
    assert agent.decide(_tool("mcp__s__send", "exec", "mcp:s"), {}, set()) == "ask"  # connectors_write
    assert agent.decide(_tool("mcp__s__send", "write", "mcp:s"), {"connectors_write": "block"}, set()) == "deny"


def test_decide_schedule_category():
    assert agent.decide(_tool("schedule_task", "write"), {}, set()) == "allow"
    assert agent.decide(_tool("update_task", "write"), {"schedule": "block"}, set()) == "deny"
    assert agent.decide(_tool("delete_task", "write"), {"schedule": "ask"}, {"delete_task"}) == "allow"


# ------------------------------------------------------------------ run_tools() harness (no DB)

class _Harness:
    """Fakes the DB + run bits run_tools needs and records what the run emitted."""

    def __init__(self, monkeypatch, tmp_path, *, headless=False, rules=None, verdict=None, cancel_before=False, on_emit=None):
        self.ctx = ToolContext("conv-behavior", tmp_path, lambda e: None, headless=headless)
        self.events: list[dict] = []
        self.conv_events: list[tuple] = []
        self.verdict = verdict
        self.on_emit = on_emit
        self.monkeypatch = monkeypatch

        class FakeMsg:
            def __init__(self, **kw):
                self.__dict__.update(kw)

        class FakeSession:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *a):
                return False

            def add(self, _m):
                pass

            async def commit(self):
                pass

            async def execute(self, _q):
                class R:
                    def scalar_one(self):
                        return FakeMsg(id="m1", tool_calls=[], usage={})
                return R()

        async def emit_event(*a, **k):
            self.conv_events.append(a)

        monkeypatch.setattr(agent, "SessionLocal", lambda: FakeSession())
        monkeypatch.setattr(agent, "emit_event", emit_event)
        self.run = SimpleNamespace(id="r1", cancel=asyncio.Event(), emit=self.emit, approvals={}, headless=headless,
                                   usage={"input": 0, "output": 0, "cost": 0.0, "calls": 0}, final_text="", error_detail=None)
        if cancel_before:
            self.run.cancel.set()
        self.rc = SimpleNamespace(run=self.run, conv_id=self.ctx.conversation_id, rules=rules or {"commands": "ask"}, tctx=self.ctx,
                                  headless=headless, task_run_id=None, only_tools=None, call=False)
        agent.MANAGER.session_allow.pop(self.ctx.conversation_id, None)

    async def emit(self, ev):
        self.events.append(ev)
        if self.on_emit:
            self.on_emit(self, ev)
        if ev.get("type") in ("approval_request", "question_request") and self.verdict == "timeout":
            # Nobody answers: shorten the approval wait so the test does not sit for 600 s.
            original = agent._race

            async def race(coro, cancel, _orig=original):
                return await _orig(asyncio.wait_for(coro, 0.05), cancel)

            self.monkeypatch.setattr(agent, "_race", race)
        elif ev.get("type") in ("approval_request", "question_request") and self.verdict is not None:
            self.run.approvals[ev["id"]].set_result(self.verdict)

    def state(self, name, args, cid="call0"):
        call = {"id": cid, "name": name, "args": args, "status": "pending"}
        last = {"role": "assistant", "tool_calls": [call], "_msg_id": "m1"}
        return {"history": [last], "pending": [call], "iterations": 1, "tokens": 0, "stop": None}, call

    async def run_tool(self, name, args, cid="call0"):
        state, call = self.state(name, args, cid)
        out = await agent.run_tools(state, {"configurable": {"rc": self.rc}})
        return call, out


def _visible(monkeypatch, tools):
    monkeypatch.setattr(agent, "visible_tools", lambda rc: {t.name: t for t in tools})


def test_run_tools_unknown_tool_is_an_error_result(monkeypatch, tmp_path):
    h = _Harness(monkeypatch, tmp_path)
    _visible(monkeypatch, [])
    call, out = asyncio.run(h.run_tool("nope", {}))
    assert call["is_error"] and call["status"] == "error" and "unknown tool 'nope'" in call["result"]
    assert out["stop"] is None
    assert [e["type"] for e in h.events] == ["tool_result"] and h.events[0]["is_error"] is True


def test_run_tools_deny_rule_skips_the_handler(monkeypatch, tmp_path):
    ran = []

    async def handler(_a, _c):
        ran.append(1)
        return "should not run"

    h = _Harness(monkeypatch, tmp_path, rules={"commands": "block"})
    _visible(monkeypatch, [_tool("bash", "exec", handler=handler)])
    call, _ = asyncio.run(h.run_tool("bash", {"command": "echo hi"}))
    assert ran == []
    assert call["is_error"] and "denied 'bash'" in call["result"]
    assert not any(e["type"] == "approval_request" for e in h.events)


@pytest.mark.parametrize("verdict,ok,result", [
    ("allow", True, "ok"),
    ("allow_session", True, "ok"),
    ("deny", False, "denied 'bash'"),
    ("timeout", False, "denied 'bash'"),  # an approval that is never answered becomes a deny
])
def test_run_tools_ask_path_and_verdicts(monkeypatch, tmp_path, verdict, ok, result):
    h = _Harness(monkeypatch, tmp_path, verdict=verdict)
    _visible(monkeypatch, [_tool("bash", "exec")])
    call, out = asyncio.run(h.run_tool("bash", {"command": "echo hi"}))
    assert {k: v for k, v in h.events[0].items() if k != "i"} == {"type": "approval_request", "id": "call0", "name": "bash", "args": {"command": "echo hi"}, "access": "exec"}
    assert (not call["is_error"]) is ok
    assert result in call["result"]
    assert out["stop"] is None
    expected = "deny" if verdict == "timeout" else verdict
    assert any(a[2] == "approval" and a[3]["verdict"] == expected for a in h.conv_events)


def test_run_tools_allow_session_softens_later_asks_but_never_exec(monkeypatch, tmp_path):
    h = _Harness(monkeypatch, tmp_path, verdict="allow_session")
    _visible(monkeypatch, [_tool("write_file", "write"), _tool("bash", "exec")])
    asyncio.run(h.run_tool("write_file", {"path": "a", "content": "x"}, cid="c0"))
    asyncio.run(h.run_tool("write_file", {"path": "b", "content": "y"}, cid="c1"))
    asks = [e["id"] for e in h.events if e["type"] == "approval_request"]
    assert asks == ["c0"], "a non-exec tool approved with allow_session does not ask again in this conversation"
    asyncio.run(h.run_tool("bash", {"command": "echo ok"}, cid="c2"))
    asyncio.run(h.run_tool("bash", {"command": "echo ok"}, cid="c3"))
    asks = [e["id"] for e in h.events if e["type"] == "approval_request"]
    assert asks == ["c0", "c2", "c3"], "exec (bash) is approved per call: allow_session must not unlock later commands"


def test_run_tools_ask_user_interactive_waits_for_the_answer(monkeypatch, tmp_path):
    h = _Harness(monkeypatch, tmp_path, verdict="Option A")
    _visible(monkeypatch, [_tool("ask_user", "internal")])
    call, _ = asyncio.run(h.run_tool("ask_user", {"question": "Which one?", "options": ["Option A", "Option B"]}))
    assert h.events[0]["type"] == "question_request" and h.events[0]["options"] == ["Option A", "Option B"]
    assert not call["is_error"] and "User answered: Option A" in call["result"]


def test_run_tools_ask_user_denied_when_cancelled_while_waiting(monkeypatch, tmp_path):
    h = _Harness(monkeypatch, tmp_path)
    _visible(monkeypatch, [_tool("ask_user", "internal")])

    async def go():
        state, call = h.state("ask_user", {"question": "Which one?", "options": ["A", "B"]})
        task = asyncio.create_task(agent.run_tools(state, {"configurable": {"rc": h.rc}}))
        while not any(e["type"] == "question_request" for e in h.events):
            await asyncio.sleep(0.01)
        h.run.cancel.set()
        out = await asyncio.wait_for(task, 5)
        return call, out

    call, out = asyncio.run(go())
    assert call["is_error"] and call["result"] == "The user did not answer."
    assert out["stop"] == "cancelled"
    assert h.run.approvals == {}, "the pending question must be cleared"


def test_run_tools_ask_user_headless_is_refused_without_asking(monkeypatch, tmp_path):
    h = _Harness(monkeypatch, tmp_path, headless=True)
    _visible(monkeypatch, [_tool("ask_user", "internal")])
    call, out = asyncio.run(h.run_tool("ask_user", {"question": "Which one?", "options": ["A", "B"]}))
    assert call["is_error"] and "No one can answer right now" in call["result"]
    assert not any(e["type"] == "question_request" for e in h.events)
    assert h.run.approvals == {}
    assert out["stop"] is None


def test_run_tools_cancel_before_a_call_does_not_run_the_handler(monkeypatch, tmp_path):
    ran = []

    async def handler(_a, _c):
        ran.append(1)
        return "ok"

    h = _Harness(monkeypatch, tmp_path, cancel_before=True)
    _visible(monkeypatch, [_tool("read_file", handler=handler)])
    call, out = asyncio.run(h.run_tool("read_file", {"path": "x"}))
    assert ran == []
    assert call["is_error"] and call["result"] == "cancelled by user"
    assert out["stop"] == "cancelled"


def test_run_tools_cancel_during_a_call_interrupts_it(monkeypatch, tmp_path):
    started = asyncio.Event()

    async def handler(_a, _c):
        started.set()
        await asyncio.sleep(30)
        return "late"

    h = _Harness(monkeypatch, tmp_path)
    _visible(monkeypatch, [_tool("read_file", handler=handler)])

    async def go():
        state, call = h.state("read_file", {"path": "x"})
        task = asyncio.create_task(agent.run_tools(state, {"configurable": {"rc": h.rc}}))
        await asyncio.wait_for(started.wait(), 5)
        h.run.cancel.set()
        out = await asyncio.wait_for(task, 5)
        return call, out

    t0 = time.time()
    call, out = asyncio.run(go())
    assert time.time() - t0 < 5, "cancel must interrupt the running tool, not wait for it"
    assert call["is_error"] and call["result"] == "cancelled by user"
    assert out["stop"] == "cancelled"


def test_run_tools_tool_error_is_reported_verbatim(monkeypatch, tmp_path):
    async def handler(_a, _c):
        raise ToolError("file not found")

    h = _Harness(monkeypatch, tmp_path)
    _visible(monkeypatch, [_tool("read_file", handler=handler)])
    call, out = asyncio.run(h.run_tool("read_file", {"path": "x"}))
    assert call["is_error"] and call["result"] == "file not found"
    assert out["stop"] is None
    assert h.events[-1]["type"] == "tool_result" and h.events[-1]["is_error"] is True


def test_run_tools_unexpected_exception_is_contained_and_traced(monkeypatch, tmp_path):
    async def handler(_a, _c):
        raise RuntimeError("boom")

    h = _Harness(monkeypatch, tmp_path)
    _visible(monkeypatch, [_tool("read_file", handler=handler)])
    call, out = asyncio.run(h.run_tool("read_file", {"path": "x"}))
    assert call["is_error"] and call["result"] == "tool failed unexpectedly (RuntimeError)"
    assert out["stop"] is None
    assert any(a[2] == "tool_crash" and a[3] == {"tool": "read_file", "error": "RuntimeError"} for a in h.conv_events)


def test_run_tools_timeout_is_reported(monkeypatch, tmp_path):
    async def handler(_a, _c):
        await asyncio.sleep(30)
        return "late"

    h = _Harness(monkeypatch, tmp_path)
    _visible(monkeypatch, [_tool("read_file", handler=handler)])
    monkeypatch.setattr(agent, "get_settings", lambda: SimpleNamespace(tool_timeout_s=0.01, tool_output_limit=20_000))
    call, out = asyncio.run(h.run_tool("read_file", {"path": "x"}))
    assert call["is_error"] and call["result"] == "tool timed out"
    assert out["stop"] is None


def test_run_tools_large_output_spills_to_a_file_and_points_the_model_at_it(monkeypatch, tmp_path):
    big = "x" * 1000

    async def handler(_a, _c):
        return big

    h = _Harness(monkeypatch, tmp_path)
    _visible(monkeypatch, [_tool("read_file", handler=handler)])
    monkeypatch.setattr(agent, "get_settings", lambda: SimpleNamespace(tool_timeout_s=60, tool_output_limit=100))
    call, _ = asyncio.run(h.run_tool("read_file", {"path": "x"}))
    assert not call["is_error"]
    assert call["result"].startswith("[output truncated: showing 100 of 1000 chars; full output saved to .out/")
    saved = list((tmp_path / ".out").glob("*.txt"))
    assert len(saved) == 1 and saved[0].read_text() == big


# ------------------------------------------------------------------ call_model(): loop limits (no model call)

class _FakeMsg:
    def __init__(self):
        self.id = "m1"


class _FakeSession:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    def add(self, m):
        m.id = "m1"

    async def commit(self):
        pass

    async def execute(self, _q):
        class R:
            def scalar_one(self):
                return _FakeMsg()
        return R()


def _call_model_harness(monkeypatch):
    called = []

    async def fake_stream(spec, system, messages, tools):
        called.append(1)
        yield {"type": "text", "delta": "ok"}

    async def fake_usage(*a, **k):
        return {"input": 1, "output": 1, "cached": 0, "cost": 0.0}

    async def fake_event(*a, **k):
        return None

    monkeypatch.setattr(agent, "SessionLocal", lambda: _FakeSession())
    monkeypatch.setattr(agent, "stream_chat", fake_stream)
    monkeypatch.setattr(agent, "record_usage", fake_usage)
    monkeypatch.setattr(agent, "emit_event", fake_event)
    monkeypatch.setattr(agent, "visible_tools", lambda rc: {})

    async def fake_deliver(_cid):
        return []

    monkeypatch.setattr(agent.mailbox, "deliver", fake_deliver)
    return called


def _rc(monkeypatch, *, max_iter=25, token_budget=10_000, deadline=9e18, cancel=False, tokens=0, iterations=0):
    events = []

    async def emit(ev):
        events.append(ev)

    run = SimpleNamespace(cancel=asyncio.Event(), emit=emit, usage={"input": 0, "output": 0, "cost": 0.0, "calls": 0},
                          final_text="", error_detail=None, approvals={}, headless=False, token_budget=token_budget)
    if cancel:
        run.cancel.set()
    rc = SimpleNamespace(run=run, conv_id="c1", rules={}, model_cfg=SimpleNamespace(label="m"), provider=SimpleNamespace(), spec=None,
                         system=[{"text": "s", "cache": True}], tctx=SimpleNamespace(active_tools=set(), mcp_servers={}),
                         max_iter=max_iter, token_budget=token_budget, deadline=deadline, task_run_id=None, msg_ids={}, only_tools=None, call=False)
    state = {"history": [{"role": "user", "text": "hi"}], "pending": [], "iterations": iterations, "tokens": tokens, "stop": None}
    return rc, state, run, events


def test_call_model_stops_at_max_iterations_without_calling_the_model(monkeypatch):
    called = _call_model_harness(monkeypatch)
    rc, state, _run, _events = _rc(monkeypatch, max_iter=2, iterations=2)
    out = asyncio.run(agent.call_model(state, {"configurable": {"rc": rc}}))
    assert out["stop"] == "max_iterations" and out["pending"] == []
    assert called == []


def test_call_model_stops_when_the_token_budget_is_spent(monkeypatch):
    called = _call_model_harness(monkeypatch)
    rc, state, _run, events = _rc(monkeypatch, token_budget=100, tokens=100)
    out = asyncio.run(agent.call_model(state, {"configurable": {"rc": rc}}))
    assert out["stop"] == "token_budget" and out["pending"] == []
    assert called == []
    assert any(e["type"] == "error" and "token budget spent" in e["message"] for e in events)


def test_call_model_stops_on_deadline(monkeypatch):
    called = _call_model_harness(monkeypatch)
    rc, state, _run, _events = _rc(monkeypatch, deadline=time.time() - 1)
    out = asyncio.run(agent.call_model(state, {"configurable": {"rc": rc}}))
    assert out["stop"] == "timeout" and out["pending"] == []
    assert called == []


def test_call_model_stops_when_cancelled(monkeypatch):
    called = _call_model_harness(monkeypatch)
    rc, state, _run, _events = _rc(monkeypatch, cancel=True)
    out = asyncio.run(agent.call_model(state, {"configurable": {"rc": rc}}))
    assert out["stop"] == "cancelled" and out["pending"] == []
    assert called == []


def test_call_model_runs_under_the_limits(monkeypatch):
    called = _call_model_harness(monkeypatch)
    rc, state, _run, _events = _rc(monkeypatch, max_iter=2, token_budget=10_000)
    out = asyncio.run(agent.call_model(state, {"configurable": {"rc": rc}}))
    assert called == [1]
    assert out.get("stop") is None and out["iterations"] == 1 and out["tokens"] == 2  # 'stop' absent = keep going


# ------------------------------------------------------------------ _execute(): limit wrap-up (no DB)

class _Store:
    def __init__(self):
        self.msgs = {}
        self.counter = 0
        self.conv = SimpleNamespace(id="c1", active_tools={})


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

    async def commit(self):
        pass

    async def get(self, _cls, _id):
        return self.store.conv if _id == "c1" else None

    async def execute(self, q):
        params = q.compile().params
        mid = params.get("id_1") or next(iter(params.values()), None)
        store = self.store

        class R:
            def scalar_one(self):
                return store.msgs.get(mid) or SimpleNamespace(id=mid, usage={})
        return R()


def _execute_harness(monkeypatch, tmp_path, *, max_iter=1, cancel=False):
    store = _Store()
    calls = []

    async def fake_stream(spec, system, messages, tools):
        calls.append({"messages": messages, "tools": tools})
        if messages and messages[-1].get("text") == agent.WRAP_UP:
            yield {"type": "text", "delta": "Partial report"}
            yield {"type": "usage", "input": 5, "output": 2, "cached": 0}
            return
        yield {"type": "tool_call", "id": "c1", "name": "read_file", "args": {"path": "x"}}
        yield {"type": "usage", "input": 5, "output": 2, "cached": 0}

    async def fake_usage(*a, **k):
        return {"input": 5, "output": 2, "cached": 0, "cost": 0.0}

    async def fake_event(*a, **k):
        return None

    monkeypatch.setattr(agent, "SessionLocal", lambda: _StoreSession(store))
    monkeypatch.setattr(agent, "stream_chat", fake_stream)
    monkeypatch.setattr(agent, "record_usage", fake_usage)
    monkeypatch.setattr(agent, "emit_event", fake_event)
    monkeypatch.setattr(agent, "visible_tools", lambda rc: {"read_file": _tool("read_file")})

    async def fake_has_pending(_cid):
        return False

    async def fake_deliver(_cid):
        return []

    monkeypatch.setattr(agent.mailbox, "has_pending", fake_has_pending)
    monkeypatch.setattr(agent.mailbox, "deliver", fake_deliver)
    run = agent.Run("c1", True)
    if cancel:
        run.cancel.set()
    tctx = ToolContext("c1", tmp_path, run.emit)
    rc = SimpleNamespace(run=run, conv_id="c1", rules={}, model_cfg=SimpleNamespace(label="m"), provider=SimpleNamespace(), spec=None,
                         system=[{"text": "s", "cache": True}], tctx=tctx, max_iter=max_iter, token_budget=10_000,
                         deadline=time.time() + 60, task_run_id=None, msg_ids={}, only_tools=None, call=False,
                         history_budget=0, history=[], conv=None, compacted=0, compact_failed=0)
    return rc, run, calls, store


def test_limit_stop_ends_with_a_written_report(monkeypatch, tmp_path):
    rc, run, calls, store = _execute_harness(monkeypatch, tmp_path, max_iter=1)
    asyncio.run(agent._execute(rc, [{"role": "user", "text": "do the long task"}]))
    assert run.stop_reason == "max_iterations"
    assert run.final_text == "Partial report"
    assert len(calls) == 2, "one normal round + one wrap-up call"
    assert calls[-1]["messages"][-1] == {"role": "user", "text": agent.WRAP_UP}
    assert len(store.msgs) == 2, "the wrap-up prompt is not saved as a message"
    assert any(e["type"] == "done" and e["stop_reason"] == "max_iterations" for e in run.events)


def test_cancelled_run_makes_no_wrap_up_call(monkeypatch, tmp_path):
    rc, run, calls, _store = _execute_harness(monkeypatch, tmp_path, max_iter=1, cancel=True)
    asyncio.run(agent._execute(rc, [{"role": "user", "text": "do the long task"}]))
    assert run.stop_reason == "cancelled"
    assert calls == []


def test_execute_saves_active_tools_including_mcp_cache_fallback(monkeypatch, tmp_path):
    rc, _run, _calls, store = _execute_harness(monkeypatch, tmp_path, max_iter=1, cancel=True)
    definition = {"name": "create_issue", "description": "Create", "schema": {"type": "object", "properties": {}}, "readonly": False}
    cached = {"name": "list_issues", "description": "List", "schema": {"type": "object", "properties": {}}, "readonly": True}
    rc.tctx.active_tools["mcp__github__create_issue"] = None
    rc.tctx.tool_defs["mcp__github__create_issue"] = definition
    rc.tctx.active_tools["mcp__github__list_issues"] = None
    rc.tctx.mcp_servers["github"] = {"provider": "mcp", "tools_cache": [cached]}
    rc.tctx.active_tools["mcp__composio-notion__missing"] = None
    rc.tctx.mcp_servers["composio-notion"] = {"provider": "composio", "tools_cache": []}
    asyncio.run(agent._execute(rc, [{"role": "user", "text": "hi"}]))
    assert store.conv.active_tools == {"mcp__github__create_issue": definition, "mcp__github__list_issues": cached}


def test_run_tools_marks_called_mcp_tools_as_used(monkeypatch, tmp_path):
    h = _Harness(monkeypatch, tmp_path, rules={"connectors_write": "allow"})
    _visible(monkeypatch, [_tool("mcp__github__create_issue", "exec", "mcp:github")])
    asyncio.run(h.run_tool("mcp__github__create_issue", {}))
    assert h.ctx.used_tools == {"mcp__github__create_issue"}


# ------------------------------------------------------------------ scheduler <-> runtime hand-off (no top-level cycle)

def test_scheduler_does_not_import_the_agent_at_module_level():
    """scheduler -> agent at top level would close agent -> builtin -> schedule -> scheduler -> agent."""
    import ast
    from pathlib import Path
    tree = ast.parse((Path(__file__).resolve().parents[1] / "app" / "scheduler.py").read_text())
    top = [n for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom))]
    names = {a.name for n in top if isinstance(n, ast.ImportFrom) for a in n.names}
    mods = {n.module for n in top if isinstance(n, ast.ImportFrom)}
    assert "agent" not in names and "agent" not in mods
    assert "builtin" not in mods and "tools" not in mods


def test_runtime_handoff_raises_until_an_entry_point_binds_it(monkeypatch):
    from app import runtime
    monkeypatch.setattr(runtime, "_start_run", None)
    with pytest.raises(RuntimeError, match="agent runtime not bound"):
        asyncio.run(runtime.start_run("conv", "text"))


def test_runtime_handoff_follows_the_agent_start_run(monkeypatch):
    """run_task resolves app.runtime.start_run, which forwards to the *current* app.agent.start_run (so a patched one wins)."""
    from app import runtime
    seen = []

    async def fake_start_run(*a, **k):
        seen.append((a, k))
        return "run"

    monkeypatch.setattr(agent, "start_run", fake_start_run)
    assert asyncio.run(runtime.start_run("conv", "text", headless=True)) == "run"
    assert seen == [(("conv", "text"), {"headless": True})]
