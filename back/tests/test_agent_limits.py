"""Regressions found after manual testing: caps count running agents only, nothing stays "running" or unread,
and a resumed agent still knows what it did. DB tests need DATABASE_URL."""
from datetime import timedelta

import pytest
from test_side import NEEDS_DB, _reset_manager, _run_db

from app import agent, runtime, side
from app.db import SessionLocal
from app.models import Conversation, Message, Usage, now, uid
from app.tools import agents
from app.tools.base import ToolContext, ToolError


def _ctx(root: str) -> ToolContext:
    async def emit(_ev):
        return None

    return ToolContext(root, None, emit, False, None, 1000, 10, {})


async def _root(*statuses: str) -> tuple[str, list[str]]:
    root = f"root-{uid()}"
    ids = [f"a-{uid()}" for _ in statuses]
    async with SessionLocal() as s:
        s.add(Conversation(id=root, kind="chat", title="Root"))
        for cid, status in zip(ids, statuses, strict=True):
            s.add(Conversation(id=cid, kind="agent", title="W", parent_id=root, root_id=root, depth=1, agent_status=status))
        await s.commit()
    return root, ids


@pytest.fixture
def started(monkeypatch):
    calls: list[str] = []

    async def fake_start_run(conv_id, *a, **k):
        calls.append(conv_id)

    monkeypatch.setattr(runtime, "start_run", fake_start_run)
    _reset_manager()
    return calls


@NEEDS_DB
def test_finished_agents_do_not_count_against_the_limit(started):
    async def go():
        root, _ = await _root(*["done"] * 30, "cancelled", "failed")
        assert await agents.spawn_agent({"title": "t", "task": "x", "context": "y"}, _ctx(root))
        assert len(started) == 1

    _run_db(go)


@NEEDS_DB
def test_running_agents_do_count_against_the_limit(started):
    async def go():
        root, _ = await _root(*["running"] * 4)
        with pytest.raises(ToolError, match="concurrent agents running"):
            await agents.spawn_agent({"title": "t", "task": "x", "context": "y"}, _ctx(root))

    _run_db(go)


@NEEDS_DB
def test_budget_starts_over_when_the_user_speaks_again(started):
    async def go():
        root, (child,) = await _root("done")
        async with SessionLocal() as s:
            s.add(Usage(provider="p", model="m", input_tokens=2_000_000, conversation_id=child, ts=now() - timedelta(minutes=5)))
            s.add(Message(conversation_id=root, role="user", text="earlier", created_at=now() - timedelta(minutes=10)))
            await s.commit()
        args = {"title": "t", "task": "x", "context": "y"}
        with pytest.raises(ToolError, match="token budget"):
            await agents.spawn_agent(args, _ctx(root))
        async with SessionLocal() as s:
            s.add(Message(conversation_id=root, role="user", text="again"))
            await s.commit()
        assert await agents.spawn_agent(args, _ctx(root))

    _run_db(go)


@NEEDS_DB
def test_agent_that_cannot_start_does_not_stay_running(monkeypatch):
    async def boom(*a, **k):
        raise ValueError("No model configured.")

    monkeypatch.setattr(runtime, "start_run", boom)
    _reset_manager()

    async def go():
        root, _ = await _root()
        with pytest.raises(ToolError, match="could not start"):
            await agents.spawn_agent({"title": "t", "task": "x", "context": "y"}, _ctx(root))
        async with SessionLocal() as s:
            rows = await agents._tree_agents(s, root)
        assert [c.agent_status for c in rows] == ["failed"]

    _run_db(go)


@NEEDS_DB
def test_stopping_keeps_the_outcome_of_finished_agents(started):
    async def go():
        root, (child,) = await _root("running")
        grandchild = f"g-{uid()}"
        async with SessionLocal() as s:
            s.add(Conversation(id=grandchild, kind="agent", title="G", parent_id=child, root_id=root, depth=2, agent_status="done"))
            await s.commit()
        assert await agents.stop_tree(child) == 1
        async with SessionLocal() as s:
            assert (await s.get(Conversation, grandchild)).agent_status == "done"

    _run_db(go)


@NEEDS_DB
def test_side_answer_wakes_an_idle_asker(started):
    async def go():
        root, (child,) = await _root("running")
        await side._post_answer(root, child, "q1", "halfway there", "UTC")
        assert started == [root]

    _run_db(go)


@NEEDS_DB
def test_side_answer_does_not_revive_a_finished_agent(started):
    async def go():
        root, (child,) = await _root("done")
        await side._post_answer(child, root, "q1", "late answer", "UTC")
        assert started == []

    _run_db(go)


@NEEDS_DB
def test_resumed_agent_sees_its_own_checkpoint():
    async def go():
        _, (child,) = await _root("done")
        async with SessionLocal() as s:
            task = Message(conversation_id=child, role="user", text="TASK: x")
            old = Message(conversation_id=child, role="assistant", text="old work")
            s.add_all([task])
            await s.commit()
            s.add(old)
            await s.commit()
            conv = await s.get(Conversation, child)
            conv.summary, conv.summary_upto_seq = "DID-HALF-THE-WORK", old.seq
            await s.commit()
            hist = await agent.load_history(s, conv, 24_000)
        assert hist[0]["text"] == "TASK: x"
        assert "DID-HALF-THE-WORK" in hist[1]["text"]
        assert "old work" not in str(hist)

    _run_db(go)
