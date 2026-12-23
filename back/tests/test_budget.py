"""Token budget counts new (uncached) prompt tokens + output, and history shrinking keeps user turns (no DB)."""
import asyncio
from types import SimpleNamespace

from app import agent


def _msg(role, text="", tool_calls=None):
    return {"role": role, "text": text, "tool_calls": tool_calls or []}


def test_old_tool_results_shrink_before_any_turn_is_dropped():
    big = "r" * 5000
    hist = [_msg("user", "first question")]
    for i in range(10):
        hist.append(_msg("assistant", "", [{"id": f"c{i}", "name": "read_file", "args": {"path": "a"}, "result": big if i % 2 else "small", "is_error": False}]))
    hist.append(_msg("user", "last question"))
    agent._shrink_old_results(hist, keep_recent=2)
    results = [c["result"] for m in hist for c in m.get("tool_calls") or []]
    assert results[8:] == ["small", big]  # the two most recent results are kept as they are
    assert results[:8] == ["small", agent.OLD_RESULT_NOTE] * 4  # old big ones replaced; old small ones left alone
    # user and assistant text is never touched
    assert hist[0]["text"] == "first question" and hist[-1]["text"] == "last question"


def test_call_model_counts_new_tokens_not_the_resend(monkeypatch):
    """A round that re-sends 150k of cached prompt and adds 1k new must not blow a 150k budget."""

    class FakeMsg:
        def __init__(self): self.id = "m1"; self.__dict__.update({})

    class FakeSession:
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        def add(self, m): m.id = "m1"
        async def commit(self): pass
        async def execute(self, _q):
            class R:
                def scalar_one(self): return FakeMsg()
            return R()

    async def fake_stream(spec, system, messages, tools):
        yield {"type": "text", "delta": "ok"}
        yield {"type": "usage", "input": 150_000, "output": 1_000, "cached": 140_000}
        yield {"type": "stop", "reason": "stop"}

    async def fake_usage(*a, **k):
        return {"input": 150_000, "output": 1_000, "cached": 140_000, "cost": 0.0}

    async def fake_event(*a, **k):
        return None

    monkeypatch.setattr(agent, "SessionLocal", lambda: FakeSession())
    monkeypatch.setattr(agent, "stream_chat", fake_stream)
    monkeypatch.setattr(agent, "record_usage", fake_usage)
    monkeypatch.setattr(agent, "emit_event", fake_event)

    async def fake_deliver(_cid):
        return []

    monkeypatch.setattr(agent.mailbox, "deliver", fake_deliver)
    run = SimpleNamespace(cancel=asyncio.Event(), emit=lambda e: _noop(), usage={"input": 0, "output": 0, "cost": 0.0, "calls": 0},
                          final_text="", error_detail=None, approvals={}, headless=False)
    rc = SimpleNamespace(run=run, conv_id="c1", rules={}, model_cfg=SimpleNamespace(label="m"), provider=SimpleNamespace(), spec=None,
                         system=[{"text": "s", "cache": True}], tctx=SimpleNamespace(active_tools=set(), mcp_servers={}, only_tools=None),
                         max_iter=25, token_budget=150_000, deadline=9e18, task_run_id=None, msg_ids={}, only_tools=None, call=False)
    state = {"history": [{"role": "user", "text": "hi"}], "pending": [], "iterations": 0, "tokens": 0, "stop": None}
    out = asyncio.run(agent.call_model(state, {"configurable": {"rc": rc}}))
    assert out["tokens"] == 10_000 + 1_000  # new prompt + output; the 140k cached re-send is not charged
    state2 = {**state, "iterations": 1, "tokens": out["tokens"], "pending": out["pending"]}
    state2["history"] = out["history"]
    # under budget: keeps going
    assert state2["tokens"] < rc.token_budget


async def _noop():
    return None
