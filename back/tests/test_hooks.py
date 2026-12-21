"""Lifecycle hooks (issue #3, item 2): registry, pre/post_tool_call in run_tools, repeat-failure guard, post_tool_call
rewrite of results, pre/post_compact around the compaction checkpoint. No DB, no network."""
import asyncio
from types import SimpleNamespace

import pytest

from app import agent, hooks
from app.tools.base import Tool, ToolContext, ToolError


def _tool(name, access="read", handler=None, source="builtin", policy=None):
    async def default(_a, _c):
        return "ok"
    return Tool(name, "test", {"type": "object", "properties": {}}, handler or default, access, source, policy)


class _Harness:
    """Fakes the DB + run bits run_tools needs, like test_agent_behavior._Harness (kept small here)."""

    def __init__(self, monkeypatch, tmp_path, *, verdict=None, rules=None):
        self.ctx = ToolContext(f"conv-hooks-{id(self)}", tmp_path, lambda e: None)
        self.events = []
        self.conv_events = []
        self.verdict = verdict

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

            async def get(self, _cls, _id):
                return None

            async def execute(self, _q):
                class R:
                    def scalar_one(self):
                        return FakeMsg(id="m1", tool_calls=[], usage={})
                return R()

        async def emit_event(*a, **k):
            self.conv_events.append(a)

        monkeypatch.setattr(agent, "SessionLocal", lambda: FakeSession())
        monkeypatch.setattr(agent, "emit_event", emit_event)

        async def emit(ev):
            self.events.append(ev)
            if ev.get("type") == "approval_request" and self.verdict:
                self.run.approvals[ev["id"]].set_result(self.verdict)

        self.run = SimpleNamespace(id="r1", cancel=asyncio.Event(), emit=emit, approvals={}, headless=False,
                                   usage={"input": 0, "output": 0, "cost": 0.0, "calls": 0}, final_text="", error_detail=None, token_budget=0)
        self.rc = SimpleNamespace(run=self.run, conv_id=self.ctx.conversation_id, rules=rules or {"commands": "ask"}, tctx=self.ctx, headless=False,
                                  task_run_id=None, only_tools=None, call=False)
        agent.MANAGER.session_allow.pop(self.ctx.conversation_id, None)

    async def run_tool(self, name, args, cid="c0", tools=None):
        call = {"id": cid, "name": name, "args": args, "status": "pending"}
        last = {"role": "assistant", "tool_calls": [call], "_msg_id": "m1"}
        state = {"history": [last], "pending": [call], "iterations": 1, "tokens": 0, "stop": None}
        original = agent.visible_tools
        agent.visible_tools = lambda rc: {t.name: t for t in (tools or [])}
        try:
            out = await agent.run_tools(state, {"configurable": {"rc": self.rc}})
        finally:
            agent.visible_tools = original
        return call, out


@pytest.fixture
def clean_hooks():
    """Keep only the built-in hooks for the duration of a test that needs a clean registry."""
    saved = {k: list(hooks.registered(k)) for k in hooks.KINDS}
    hooks.clear()
    yield
    hooks.clear()
    for k, fns in saved.items():
        for fn in fns:
            hooks.register(k, fn)


def test_registry_register_run_and_unregister(clean_hooks):
    seen = []

    def h(inp):
        seen.append(inp)
        return "allow"

    hooks.register("pre_tool_call", h)
    assert hooks.registered("pre_tool_call") == [h]
    assert asyncio.run(hooks.run_hooks("pre_tool_call", 1)) == "allow" and seen == [1]
    hooks.unregister("pre_tool_call", h)
    assert asyncio.run(hooks.run_hooks("pre_tool_call", 1)) is None
    with pytest.raises(ValueError):
        hooks.register("nope", h)


def test_broken_hook_is_ignored_and_the_next_hook_still_runs():
    saved = {k: list(hooks.registered(k)) for k in hooks.KINDS}
    hooks.register("pre_tool_call", lambda inp: 1 / 0)
    hooks.register("pre_tool_call", lambda inp: {"decision": "deny", "reason": "nope"})
    assert asyncio.run(hooks.run_hooks("pre_tool_call", None)) == {"decision": "deny", "reason": "nope"}
    hooks.clear()
    for k, fns in saved.items():
        for fn in fns:
            hooks.register(k, fn)


def test_pre_tool_call_hook_can_deny_and_the_handler_never_runs(monkeypatch, tmp_path, clean_hooks):
    ran = []

    async def handler(_a, _c):
        ran.append(1)
        return "should not run"

    hooks.register("pre_tool_call", lambda inp: {"decision": "deny", "reason": "policy says no"} if inp.tool == "web_fetch" else None)
    h = _Harness(monkeypatch, tmp_path)
    call, out = asyncio.run(h.run_tool("web_fetch", {"url": "https://x"}, tools=[_tool("web_fetch", handler=handler)]))
    assert ran == []
    assert call["is_error"] and "denied 'web_fetch': policy says no" in call["result"]
    assert not any(e["type"] == "approval_request" for e in h.events)
    assert h.conv_events[-1][2] == "tool_call" and h.conv_events[-1][3]["decision"] == "deny" and h.conv_events[-1][3]["reason"] == "policy says no"
    assert out["stop"] is None


def test_pre_tool_call_hook_can_rewrite_args(monkeypatch, tmp_path, clean_hooks):
    seen = []

    async def handler(a, _c):
        seen.append(a)
        return "ok"

    hooks.register("pre_tool_call", lambda inp: inp.args.update({"path": "rewritten.txt"}) or None)
    h = _Harness(monkeypatch, tmp_path)
    call, _ = asyncio.run(h.run_tool("read_file", {"path": "original.txt"}, tools=[_tool("read_file", handler=handler)]))
    assert seen == [{"path": "rewritten.txt"}]
    assert call["args"] == {"path": "rewritten.txt"} and not call["is_error"]


def test_pre_tool_call_hook_can_force_allow(monkeypatch, tmp_path, clean_hooks):
    hooks.register("pre_tool_call", lambda inp: "allow" if inp.tool == "bash" else None)
    h = _Harness(monkeypatch, tmp_path)
    call, _ = asyncio.run(h.run_tool("bash", {"command": "echo hi"}, tools=[_tool("bash", "exec")]))
    assert not call["is_error"] and call["result"] == "ok"
    assert not any(e["type"] == "approval_request" for e in h.events)


def test_post_tool_call_hook_sees_the_result_and_can_rewrite_it(monkeypatch, tmp_path, clean_hooks):
    seen = []

    async def handler(_a, _c):
        return "x" * 50

    def post(out):
        seen.append((out.tool, out.result, out.is_error, out.access, out.duration_ms))
        out.result = out.result[:10]

    hooks.register("post_tool_call", post)
    h = _Harness(monkeypatch, tmp_path)
    call, _ = asyncio.run(h.run_tool("read_file", {"path": "a"}, tools=[_tool("read_file", handler=handler)]))
    assert seen and seen[0][0] == "read_file" and seen[0][1] == "x" * 50 and seen[0][2] is False and seen[0][3] == "read"
    assert call["result"] == "x" * 10 and not call["is_error"]
    assert h.events[-1]["type"] == "tool_result" and h.events[-1]["result"] == "x" * 10


def test_post_tool_call_hook_sees_errors_too(monkeypatch, tmp_path, clean_hooks):
    seen = []

    async def handler(_a, _c):
        raise ToolError("boom")

    hooks.register("post_tool_call", lambda out: seen.append((out.tool, out.is_error, out.result)))
    h = _Harness(monkeypatch, tmp_path)
    call, _ = asyncio.run(h.run_tool("read_file", {"path": "a"}, tools=[_tool("read_file", handler=handler)]))
    assert seen == [("read_file", True, "boom")] and call["is_error"]


def test_builtin_repeat_failure_guard_denies_the_third_identical_call(monkeypatch, tmp_path):
    from app import hooks_builtin
    calls = []

    async def handler(_a, _c):
        calls.append(1)
        raise ToolError("file not found")

    h = _Harness(monkeypatch, tmp_path)
    tools = [_tool("read_file", handler=handler)]
    for i in range(2):
        call, _ = asyncio.run(h.run_tool("read_file", {"path": "missing.txt"}, cid=f"c{i}", tools=tools))
        assert call["is_error"] and call["result"] == "file not found"
    call, _ = asyncio.run(h.run_tool("read_file", {"path": "missing.txt"}, cid="c2", tools=tools))
    assert call["is_error"] and "already failed 2 times" in call["result"]
    assert len(calls) == 2, "the third identical call never reaches the handler"
    # a different argument is a different call
    call, _ = asyncio.run(h.run_tool("read_file", {"path": "other.txt"}, cid="c3", tools=tools))
    assert call["result"] == "file not found" and len(calls) == 3
    assert hooks_builtin.REPEAT_FAILURE_LIMIT == 2


def test_builtin_shrink_large_results_caps_only_huge_outputs(monkeypatch, tmp_path):
    from app import hooks_builtin

    async def handler(_a, _c):
        return "y" * (hooks_builtin.POST_RESULT_CHARS + 100)

    h = _Harness(monkeypatch, tmp_path)
    monkeypatch.setattr(agent, "get_settings", lambda: SimpleNamespace(tool_timeout_s=60, tool_output_limit=10_000_000))
    call, _ = asyncio.run(h.run_tool("read_file", {"path": "a"}, tools=[_tool("read_file", handler=handler)]))
    assert len(call["result"]) < hooks_builtin.POST_RESULT_CHARS + 200 and "capped at" in call["result"]
    assert not call["is_error"]


# ------------------------------------------------------------------ compaction hooks
def _compact_rc(monkeypatch, tmp_path, *, summary="SUMMARY", budget=100):
    from app import compaction
    h = _Harness(monkeypatch, tmp_path)
    events = []
    h.run.emit = lambda ev: events.append(ev) or asyncio.sleep(0)
    conv = SimpleNamespace(id="conv-hooks", summary="", summary_upto_seq=0, todos=[])

    async def fake_generate(s, conv_id, conv_, head, existing, reason):
        return summary, None

    monkeypatch.setattr(compaction, "generate_summary", fake_generate)
    rc = h.rc
    rc.history_budget = budget
    rc.conv = conv
    rc.compact_failed = 0
    rc.compacted = 0
    rc.system = [{"text": "stable", "cache": True}, {"text": "<conversation_summary>\nold\n</conversation_summary>", "cache": False}]
    rc.ctx = h.ctx
    rc.run = h.run
    return h, rc, conv, events


def test_pre_and_post_compact_hooks_can_adjust_or_cancel_the_summary(monkeypatch, tmp_path, clean_hooks):
    from app import compaction
    h, rc, conv, events = _compact_rc(monkeypatch, tmp_path)
    hist = [{"role": "user", "text": f"msg {i} " + "z" * 300, "seq": i + 1} for i in range(10)]
    seen = []

    def pre(inp):
        seen.append(("pre", inp.trigger, len(inp.head), len(inp.tail), inp.summary))
        if inp.summary:  # the second pre call carries the model's summary: hooks may adjust it before it is stored
            inp.summary = inp.summary + " [adjusted by hook]"
        return None

    def post(inp):
        seen.append(("post", inp.tokens_before, inp.tokens_after, inp.summary))
        inp.summary = inp.summary + " [post]"
        return None

    hooks.register("pre_compact", pre)
    hooks.register("post_compact", post)
    new = asyncio.run(agent._maybe_compact(rc, {"history": hist}))
    assert new[0]["role"] == "user" and new[0]["compacted"] is True
    assert new[0]["text"].startswith(compaction.HANDOFF_PREFIX) and "[adjusted by hook] [post]" in new[0]["text"]
    assert conv.summary == "SUMMARY [adjusted by hook] [post]"
    folded = [m for m in hist if m not in new]
    assert folded and conv.summary_upto_seq == folded[-1]["seq"], "the checkpoint covers exactly the folded messages"
    assert [s[0] for s in seen] == ["pre", "pre", "post"], "pre runs before and after the model summary; post after the new history exists"
    assert "compacted" in [a[2] for a in h.conv_events]
    assert any(e["type"] == "compact" and e["status"] == "done" for e in events)


def test_pre_compact_hook_can_cancel_and_the_history_is_left_alone(monkeypatch, tmp_path, clean_hooks):
    from app import compaction
    h, rc, conv, events = _compact_rc(monkeypatch, tmp_path)
    hist = [{"role": "user", "text": f"msg {i} " + "z" * 300, "seq": i + 1} for i in range(10)]
    hooks.register("pre_compact", lambda inp: {"cancel": True, "reason": "keep raw history"})
    new = asyncio.run(agent._maybe_compact(rc, {"history": hist}))
    assert new is hist and conv.summary == ""
    assert not any(e["type"] == "compact" for e in events)
    assert any(a[2] == "compaction_cancelled" and a[3]["reason"] == "keep raw history" for a in h.conv_events)
    assert compaction.HANDOFF_PREFIX.startswith("Another language model started to solve this problem")


def test_compaction_failure_keeps_the_old_history_and_stops_retrying(monkeypatch, tmp_path, clean_hooks):
    from app import compaction
    h, rc, conv, events = _compact_rc(monkeypatch, tmp_path)

    async def failing(*a, **k):
        return None, "provider down"

    monkeypatch.setattr(compaction, "generate_summary", failing)
    hist = [{"role": "user", "text": f"msg {i} " + "z" * 300, "seq": i + 1} for i in range(10)]
    assert asyncio.run(agent._maybe_compact(rc, {"history": hist})) is hist
    assert rc.compact_failed == 1 and any(e["type"] == "compact" and e["status"] == "failed" for e in events)
    assert any(a[2] == "compaction_error" for a in h.conv_events)
    rc.compact_failed = 2
    assert asyncio.run(agent._maybe_compact(rc, {"history": hist})) is hist, "after two failures compaction is not retried"


def test_compaction_below_budget_does_nothing(monkeypatch, tmp_path, clean_hooks):
    h, rc, conv, events = _compact_rc(monkeypatch, tmp_path, budget=100_000)
    hist = [{"role": "user", "text": "short", "seq": 1}]
    assert asyncio.run(agent._maybe_compact(rc, {"history": hist})) is hist
    assert events == [] and conv.summary == ""
