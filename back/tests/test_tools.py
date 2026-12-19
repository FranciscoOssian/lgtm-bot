"""Read-before-edit is enforced by the code, not only by the prompt (no DB)."""
import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.tools import builtin
from app.tools.base import ToolContext, ToolError


def _ctx(tmp_path: Path) -> ToolContext:
    async def emit(_e):
        pass
    return ToolContext("c1", tmp_path, emit)


def test_edit_requires_a_prior_read(tmp_path):
    (tmp_path / "a.txt").write_text("hello world")
    ctx = _ctx(tmp_path)
    with pytest.raises(ToolError, match="read a.txt first"):
        asyncio.run(builtin.edit_file({"path": "a.txt", "old_string": "world", "new_string": "there"}, ctx))
    assert (tmp_path / "a.txt").read_text() == "hello world"
    out = asyncio.run(builtin.read_file({"path": "a.txt"}, ctx))
    assert out.startswith(f"{builtin.READ_HEADER} a.txt sha=")
    assert "hello world" in out
    asyncio.run(builtin.edit_file({"path": "a.txt", "old_string": "world", "new_string": "there"}, ctx))
    assert (tmp_path / "a.txt").read_text() == "hello there"


def test_edit_refuses_when_file_changed_after_read(tmp_path):
    f = tmp_path / "a.txt"
    f.write_text("one")
    ctx = _ctx(tmp_path)
    asyncio.run(builtin.read_file({"path": "a.txt"}, ctx))
    f.write_text("one changed by someone else")
    with pytest.raises(ToolError, match="changed since it was read"):
        asyncio.run(builtin.edit_file({"path": "a.txt", "old_string": "one", "new_string": "two"}, ctx))
    assert f.read_text() == "one changed by someone else"


def test_write_existing_needs_read_new_file_does_not(tmp_path):
    (tmp_path / "b.txt").write_text("keep")
    ctx = _ctx(tmp_path)
    with pytest.raises(ToolError, match="read b.txt first"):
        asyncio.run(builtin.write_file({"path": "b.txt", "content": "x"}, ctx))
    assert (tmp_path / "b.txt").read_text() == "keep"
    asyncio.run(builtin.write_file({"path": "new/c.txt", "content": "fresh"}, ctx))
    assert (tmp_path / "new/c.txt").read_text() == "fresh"
    asyncio.run(builtin.read_file({"path": "b.txt"}, ctx))
    asyncio.run(builtin.write_file({"path": "b.txt", "content": "replaced"}, ctx))
    assert (tmp_path / "b.txt").read_text() == "replaced"


def test_edit_fails_high_on_ambiguous_or_missing_match(tmp_path):
    (tmp_path / "a.txt").write_text("x x")
    ctx = _ctx(tmp_path)
    asyncio.run(builtin.read_file({"path": "a.txt"}, ctx))
    with pytest.raises(ToolError, match="matches 2 places"):
        asyncio.run(builtin.edit_file({"path": "a.txt", "old_string": "x", "new_string": "y"}, ctx))
    asyncio.run(builtin.edit_file({"path": "a.txt", "old_string": "x", "new_string": "y", "replace_all": True}, ctx))
    assert (tmp_path / "a.txt").read_text() == "y y"


def test_seed_from_history_only_when_file_still_matches(tmp_path):
    (tmp_path / "a.txt").write_text("alpha")
    ctx = _ctx(tmp_path)
    res = asyncio.run(builtin.read_file({"path": "a.txt"}, ctx))
    history = [{"role": "assistant", "tool_calls": [{"id": "1", "name": "read_file", "args": {"path": "a.txt"}, "result": res, "is_error": False}]}]
    seeded = builtin.seed_read_hashes(history, tmp_path)
    assert seeded == {str((tmp_path / "a.txt").resolve()): builtin._sha(b"alpha")}
    ctx2 = _ctx(tmp_path)
    ctx2.read = seeded
    asyncio.run(builtin.edit_file({"path": "a.txt", "old_string": "alpha", "new_string": "beta"}, ctx2))
    assert (tmp_path / "a.txt").read_text() == "beta"
    # changed on disk after the historical read -> must read again
    (tmp_path / "a.txt").write_text("gamma")
    assert builtin.seed_read_hashes(history, tmp_path) == {}


def test_seed_ignores_partial_or_truncated_reads(tmp_path):
    (tmp_path / "a.txt").write_text("line1\nline2\n")
    ctx = _ctx(tmp_path)
    partial = asyncio.run(builtin.read_file({"path": "a.txt", "offset": 2}, ctx))
    full = asyncio.run(builtin.read_file({"path": "a.txt"}, ctx))
    truncated = full.split("\n", 1)[0] + "\n1\tline1\n…[truncated 99 chars]"
    for res in (partial, truncated):
        history = [{"role": "assistant", "tool_calls": [{"id": "1", "name": "read_file", "args": {"path": "a.txt"}, "result": res, "is_error": False}]}]
        assert builtin.seed_read_hashes(history, tmp_path) == {}
    ok = [{"role": "assistant", "tool_calls": [{"id": "1", "name": "read_file", "args": {"path": "a.txt"}, "result": full, "is_error": False}]}]
    assert len(builtin.seed_read_hashes(ok, tmp_path)) == 1


def _run_harness(monkeypatch, ctx, verdict=None):
    """Fake the DB + run bits run_tools needs; returns (agent, run, rc, asked_ids)."""
    from app import agent

    class FakeMsg:
        def __init__(self, **kw): self.__dict__.update(kw)

    class FakeSession:
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        def add(self, _m): pass
        async def commit(self): pass
        async def execute(self, _q):
            class R:
                def scalar_one(self): return FakeMsg(id="m1", tool_calls=[], usage={})
            return R()

    monkeypatch.setattr(agent, "SessionLocal", lambda: FakeSession())

    async def emit_event(*a, **k):
        return None

    monkeypatch.setattr(agent, "emit_event", emit_event)
    asked = []

    async def emit(ev):
        if ev.get("type") == "approval_request":
            asked.append(ev["id"])
            if verdict:
                run.approvals[ev["id"]].set_result(verdict)

    run = SimpleNamespace(id="r1", cancel=asyncio.Event(), emit=emit, approvals={}, headless=False)
    rc = SimpleNamespace(run=run, conv_id=ctx.conversation_id, rules={"commands": "ask"}, tctx=ctx, headless=False,
                         task_run_id=None, only_tools=None, call=False)
    agent.MANAGER.session_allow.pop(ctx.conversation_id, None)
    return agent, run, rc, asked


def _tool_state(name, args, cid="call0"):
    call = {"id": cid, "name": name, "args": args, "status": "pending"}
    last = {"role": "assistant", "tool_calls": [call], "_msg_id": "m1"}
    return {"history": [last], "pending": [call], "iterations": 1, "tokens": 0}, call


def test_bash_clears_read_state(monkeypatch, tmp_path):
    """After a shell command the run cannot know what changed: edits must re-read."""
    ctx = ToolContext("c-bash", tmp_path, lambda e: None)
    ctx.read = {"/x": "sha"}
    agent, _run, rc, _asked = _run_harness(monkeypatch, ctx, verdict="allow")
    state, call = _tool_state("bash", {"command": "echo hi"})
    out = asyncio.run(agent.run_tools(state, {"configurable": {"rc": rc}}))
    assert ctx.read == {}
    assert "hi" in call["result"] and out["stop"] is None


def test_allow_session_never_unlocks_exec(monkeypatch, tmp_path):
    """Approving bash with 'always' applies to that call only; the next bash asks again."""
    ctx = ToolContext("c-allow", tmp_path, lambda e: None)
    agent, _run, rc, asked = _run_harness(monkeypatch, ctx, verdict="allow_session")
    async def both():
        for i in range(2):
            state, call = _tool_state("bash", {"command": "echo ok"}, cid=f"call{i}")
            await agent.run_tools(state, {"configurable": {"rc": rc}})
            assert not call["is_error"] and "ok" in call["result"]

    asyncio.run(both())
    assert asked == ["call0", "call1"], "second bash must still ask for approval"
    assert "bash" not in agent.MANAGER.session_allow.get("c-allow", set())
