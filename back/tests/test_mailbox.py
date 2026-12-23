"""Mailbox: messages posted while a run is active are delivered between model rounds.

The provider-order test needs no database; the rest need DATABASE_URL (see tests/e2e.py for the setup).
"""
import asyncio
import os
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app import agent, mailbox
from app.db import SessionLocal, engine, init_db
from app.models import AgentMessage, Conversation, Message, uid
from app.providers import _an_messages, _oa_messages
from app.tools.base import Tool

NEEDS_DB = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs a database (set DATABASE_URL)")


# ------------------------------------------------------------------ provider message order (no DB)

def test_user_turn_after_tool_results_is_two_user_turns_for_anthropic():
    messages = [
        {"role": "user", "text": "hi"},
        {"role": "assistant", "text": "", "tool_calls": [{"id": "t1", "name": "read_file", "args": {"path": "a"}, "result": "R", "is_error": False}]},
        {"role": "user", "text": "queued"},
    ]
    an = _an_messages(messages)
    assert [m["role"] for m in an] == ["user", "assistant", "user", "user"]
    assert an[2]["content"][0]["type"] == "tool_result" and an[2]["content"][0]["tool_use_id"] == "t1"
    assert an[3]["content"] == "queued"

    oa = _oa_messages("sys", messages)
    assert [m["role"] for m in oa] == ["system", "user", "assistant", "tool", "user"]
    assert oa[3]["tool_call_id"] == "t1" and oa[4]["content"] == "queued"


# ------------------------------------------------------------------ DB helpers

def _reset_manager():
    agent.MANAGER.runs.clear()
    agent.MANAGER.by_conv.clear()
    agent.MANAGER.session_allow.clear()
    agent.MANAGER.locks.clear()


def _run(fn):
    async def go():
        await init_db()
        try:
            return await fn()
        finally:
            await engine.dispose()
    return asyncio.run(go())


async def _new_conv(title="Test"):
    async with SessionLocal() as s:
        c = Conversation(id=uid(), title=title, kind="chat")
        s.add(c)
        await s.commit()
        return c.id


def _patch_agent(monkeypatch, stream_chat_fn, visible=None):
    mc = SimpleNamespace(label="fake", model_id="fake-1", price_in=0, price_out=0, price_cached=0)
    prov = SimpleNamespace(name="fake")

    async def fake_route_model(s, conv, text, model_id):
        return "m1", {}

    async def fake_spec_for(s, mid):
        return (mc, prov, None)

    async def noop(*a, **k):
        return None

    monkeypatch.setattr(agent, "route_model", fake_route_model)
    monkeypatch.setattr(agent, "spec_for", fake_spec_for)
    monkeypatch.setattr(agent, "stream_chat", stream_chat_fn)
    monkeypatch.setattr(agent, "maybe_extract", noop)
    monkeypatch.setattr(agent, "maybe_summarize", noop)
    if visible is not None:
        monkeypatch.setattr(agent, "visible_tools", visible)


def _tool(name, handler):
    return Tool(name, "test tool", {"type": "object", "properties": {}}, handler, "internal", "builtin", None)


# ------------------------------------------------------------------ acceptance

@NEEDS_DB
def test_message_posted_during_a_slow_tool_is_delivered_in_the_next_round(monkeypatch):
    _reset_manager()

    async def scenario():
        cid = await _new_conv()
        started = asyncio.Event()
        release = asyncio.Event()
        seen = []

        async def slow_handler(_args, _ctx):
            started.set()
            await release.wait()
            return "slow done"

        async def fake_stream(spec, system, messages, tools):
            seen.append(list(messages))
            if len(seen) == 1:
                yield {"type": "tool_call", "id": "c1", "name": "slow", "args": {}}
            else:
                yield {"type": "text", "delta": "done"}
            yield {"type": "usage", "input": 1, "output": 1, "cached": 0}

        _patch_agent(monkeypatch, fake_stream, visible=lambda rc: {"slow": _tool("slow", slow_handler)})
        run = await agent.start_run(cid, "start")
        await asyncio.wait_for(started.wait(), 5)
        await mailbox.post(cid, "queued while slow")
        release.set()
        await asyncio.wait_for(run.task, 5)
        assert len(seen) >= 2
        assert any(m.get("text") == "queued while slow" for m in seen[1]), seen[1]
        async with SessionLocal() as s:
            rows = (await s.execute(select(Message).where(Message.conversation_id == cid).order_by(Message.seq))).scalars().all()
            assert any(r.role == "user" and r.text == "queued while slow" for r in rows)
            am = (await s.execute(select(AgentMessage).where(AgentMessage.to_id == cid))).scalars().all()
            assert len(am) == 1 and am[0].delivered_at is not None

    _run(scenario)


@NEEDS_DB
def test_message_posted_during_the_final_answer_starts_a_follow_up_run(monkeypatch):
    _reset_manager()

    async def scenario():
        cid = await _new_conv()
        first_started = asyncio.Event()
        release = asyncio.Event()
        calls = []

        async def fake_stream(spec, system, messages, tools):
            calls.append(list(messages))
            if len(calls) == 1:
                first_started.set()
                yield {"type": "text", "delta": "final "}
                await release.wait()
                yield {"type": "text", "delta": "answer"}
            else:
                yield {"type": "text", "delta": "follow up"}
            yield {"type": "usage", "input": 1, "output": 1, "cached": 0}

        _patch_agent(monkeypatch, fake_stream)
        first = await agent.start_run(cid, "first")
        await asyncio.wait_for(first_started.wait(), 5)
        from app.routes import chat
        res = await chat.send_message(cid, chat.MsgIn(text="during final"))
        assert res == {"run_id": first.id}
        release.set()
        await asyncio.wait_for(first.task, 10)
        follow = agent.MANAGER.runs.get(agent.MANAGER.by_conv.get(cid, ""))
        assert follow is not None and follow.id != first.id
        await asyncio.wait_for(follow.task, 10)
        assert len(calls) == 2
        assert any(m.get("text") == "during final" for m in calls[1])
        async with SessionLocal() as s:
            rows = (await s.execute(select(Message).where(Message.conversation_id == cid, Message.role == "user").order_by(Message.seq))).scalars().all()
            assert sorted(r.text for r in rows) == ["during final", "first"]
            am = (await s.execute(select(AgentMessage).where(AgentMessage.to_id == cid))).scalars().all()
            assert len(am) == 1 and am[0].delivered_at is not None

    _run(scenario)


@NEEDS_DB
def test_cancelled_run_does_not_restart_but_writes_queued_messages(monkeypatch):
    _reset_manager()

    async def scenario():
        cid = await _new_conv()
        started = asyncio.Event()

        async def hang_handler(_args, _ctx):
            started.set()
            await asyncio.sleep(30)
            return "late"

        async def fake_stream(spec, system, messages, tools):
            if messages[-1].get("text") == "start":
                yield {"type": "tool_call", "id": "c1", "name": "hang", "args": {}}
            else:
                yield {"type": "text", "delta": "should not happen"}
            yield {"type": "usage", "input": 1, "output": 1, "cached": 0}

        _patch_agent(monkeypatch, fake_stream, visible=lambda rc: {"hang": _tool("hang", hang_handler)})
        run = await agent.start_run(cid, "start")
        await asyncio.wait_for(started.wait(), 5)
        from app.routes import chat
        res = await chat.send_message(cid, chat.MsgIn(text="queued before cancel"))
        assert res == {"run_id": run.id}
        run.cancel.set()
        await asyncio.wait_for(run.task, 5)
        assert run.stop_reason == "cancelled"
        assert len(agent.MANAGER.runs) == 1 and agent.MANAGER.by_conv.get(cid) == run.id
        async with SessionLocal() as s:
            rows = (await s.execute(select(Message).where(Message.conversation_id == cid, Message.role == "user").order_by(Message.seq))).scalars().all()
            assert any(r.text == "queued before cancel" for r in rows)
            am = (await s.execute(select(AgentMessage).where(AgentMessage.to_id == cid))).scalars().all()
            assert len(am) == 1 and am[0].delivered_at is not None

    _run(scenario)


@NEEDS_DB
def test_two_concurrent_posts_on_idle_conversation_create_one_run(monkeypatch):
    _reset_manager()

    async def scenario():
        cid = await _new_conv()
        tool_started = asyncio.Event()
        release_tool = asyncio.Event()
        seen = []

        async def slow_handler(_args, _ctx):
            tool_started.set()
            await release_tool.wait()
            return "ok"

        async def fake_stream(spec, system, messages, tools):
            seen.append(list(messages))
            if len(seen) == 1:
                yield {"type": "tool_call", "id": "c1", "name": "slow", "args": {}}
            else:
                yield {"type": "text", "delta": "all done"}
            yield {"type": "usage", "input": 1, "output": 1, "cached": 0}

        _patch_agent(monkeypatch, fake_stream, visible=lambda rc: {"slow": _tool("slow", slow_handler)})
        from app.routes import chat
        a, b = await asyncio.gather(
            chat.send_message(cid, chat.MsgIn(text="first")),
            chat.send_message(cid, chat.MsgIn(text="second")),
        )
        assert a == b and a["run_id"]
        assert len(agent.MANAGER.runs) == 1
        await asyncio.wait_for(tool_started.wait(), 5)
        release_tool.set()
        run = agent.MANAGER.runs[a["run_id"]]
        await asyncio.wait_for(run.task, 5)
        assert len(agent.MANAGER.runs) == 1
        assert any(m.get("text") == "second" for call in seen for m in call)
        async with SessionLocal() as s:
            rows = (await s.execute(select(Message).where(Message.conversation_id == cid, Message.role == "user").order_by(Message.seq))).scalars().all()
            assert sorted(r.text for r in rows) == ["first", "second"]

    _run(scenario)


@NEEDS_DB
def test_conversation_route_hides_agent_messages_and_shows_pending_user_rows(monkeypatch):
    _reset_manager()

    async def scenario():
        cid = await _new_conv()
        async with SessionLocal() as s:
            s.add(Message(conversation_id=cid, role="agent_message", text='<agent_message from="child" kind="info" id="x">secret</agent_message>'))
            s.add(Message(conversation_id=cid, role="user", text="visible"))
            s.add(Message(conversation_id=cid, role="assistant", text="reply"))
            await s.commit()
        await mailbox.post(cid, "pending user")
        from app.routes import chat
        async with SessionLocal() as s:
            out = await chat.get_conversation(cid, s)
        texts = [m["text"] for m in out["messages"]]
        assert "visible" in texts and "reply" in texts and "pending user" in texts
        assert not any("agent_message" in t for t in texts)
        assert all(m["role"] in ("user", "assistant") for m in out["messages"])
        pending = [m for m in out["messages"] if m["text"] == "pending user"]
        assert pending and pending[0]["role"] == "user"
        # also through the HTTP route serialization
        import httpx

        from app import main
        from app.config import get_settings
        transport = httpx.ASGITransport(app=main.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t", headers={"X-API-Key": get_settings().api_key}) as c:
            r = await c.get(f"/api/conversations/{cid}")
            assert r.status_code == 200
            msgs = r.json()["messages"]
            assert all(m["role"] in ("user", "assistant") for m in msgs)
            assert not any("agent_message" in m["text"] for m in msgs)

    _run(scenario)
