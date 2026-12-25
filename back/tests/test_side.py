"""Side questions (phase 4, unit 01): a question to a running agent is answered from its DB transcript
without touching its history or run; NOT_KNOWN queues the question; usage is recorded.

DB tests need DATABASE_URL.
"""
import asyncio
import json
import os
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app import agent, side
from app.db import SessionLocal, engine, init_db
from app.models import AgentMessage, Conversation, Message, ModelConfig, Provider, Usage, uid
from app.providers import ProviderError
from app.tools import agents
from app.tools.base import Tool, ToolContext

NEEDS_DB = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs a database (set DATABASE_URL)")


async def _noop(*_a, **_k):
    return None


@pytest.fixture(autouse=True)
def _side_never_wakes(monkeypatch):
    """A side answer wakes an idle asker (see test_agent_limits). Here the asker is only a row: starting a real run
    would outlive the test's event loop and hold database locks."""
    monkeypatch.setattr(side, "runtime", SimpleNamespace(start_run=_noop))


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


async def _seed_pair(mc_id: str | None = None):
    """root (chat) + child (agent, running) with a fake provider/model so route_model + spec_for resolve."""
    root, child = f"root-{uid()}", f"child-{uid()}"
    prov = Provider(name=f"prov-{uid()}", kind="openai", base_url="http://127.0.0.1:1", enabled=True)
    mc = ModelConfig(id=mc_id or uid(), provider_id=prov.id, model_id="fake-1", label="fake", enabled=True)
    async with SessionLocal() as s:
        s.add(prov)
        await s.commit()
        mc.provider_id = prov.id
        s.add(mc)
        s.add(Conversation(id=root, kind="chat", title="Root"))
        s.add(Conversation(id=child, kind="agent", title="Worker", parent_id=root, root_id=root, depth=1,
                           agent_status="running", model_config_id=mc.id))
        await s.commit()
    return root, child, mc.id


def _active_run(conv_id: str) -> agent.Run:
    run = agent.Run(conv_id, True)
    agent.MANAGER.runs[run.id] = run
    agent.MANAGER.by_conv[conv_id] = run.id
    return run


# ------------------------------------------------------------------ transcript (no DB)

def test_transcript_formats_cuts_and_keeps_last_40000_chars():
    long_args = {"k": "a" * 1000}
    long_result = "r" * 3000
    msg = SimpleNamespace(role="assistant", text="hello", tool_calls=[
        {"id": "c1", "name": "read_file", "args": long_args, "result": long_result},
        {"id": "c2", "name": "bash", "args": {"command": "sleep 1"}, "status": "pending"},
    ])
    out = side.transcript([msg])
    assert "hello" in out
    assert json.dumps(long_args, ensure_ascii=False)[:500] in out
    assert json.dumps(long_args, ensure_ascii=False) not in out
    assert long_result[:1500] in out and long_result[:1501] not in out
    assert "STILL RUNNING" in out and "bash" in out
    big = SimpleNamespace(role="user", text="x" * 50_000, tool_calls=[])
    assert len(side.transcript([big])) == 40_000
    assert side.transcript([big]) == "x" * 40_000


# ------------------------------------------------------------------ DB tests

@NEEDS_DB
def test_question_answered_during_slow_tool_leaves_target_history_and_run_unchanged(monkeypatch, tmp_path):
    _reset_manager()

    async def scenario():
        root, child, _mc = await _seed_pair()
        async with SessionLocal() as s:
            s.add(Message(conversation_id=child, role="user", text="TASK: inspect data.txt"))
            await s.commit()
            msg = Message(conversation_id=child, role="assistant", text="",
                          tool_calls=[{"id": "c1", "name": "read_file", "args": {"path": "data.txt"}, "status": "pending"}])
            s.add(msg)
            await s.commit()
            mid = msg.id

        run = _active_run(child)
        started, release_tool = asyncio.Event(), asyncio.Event()

        async def slow_read(_a, _c):
            started.set()
            await release_tool.wait()
            return "file contents"

        tool = Tool("read_file", "read a file", {"type": "object", "properties": {"path": {"type": "string"}}}, slow_read, "read", "builtin", None)
        monkeypatch.setattr(agent, "visible_tools", lambda _rc: {tool.name: tool})
        monkeypatch.setattr(agent, "emit_event", _noop)
        tctx = ToolContext(child, tmp_path, run.emit, kind="agent")
        rc = SimpleNamespace(run=run, conv_id=child, rules={}, tctx=tctx, headless=True, task_run_id=None, only_tools=None,
                             call=False, conv=None)
        call = {"id": "c1", "name": "read_file", "args": {"path": "data.txt"}, "status": "pending"}
        state = {"history": [{"role": "assistant", "tool_calls": [call], "_msg_id": mid}], "pending": [call],
                 "iterations": 1, "tokens": 0, "stop": None}
        tool_task = asyncio.create_task(agent.run_tools(state, {"configurable": {"rc": rc}}))
        await asyncio.wait_for(started.wait(), 5)

        answer_started, release_answer = asyncio.Event(), asyncio.Event()
        prompts = []

        async def fake_complete(spec, system, prompt):
            prompts.append((system, prompt))
            answer_started.set()
            await release_answer.wait()
            return "It is reading data.txt.", {"input": 12, "output": 4, "cached": 0}

        monkeypatch.setattr(side, "complete_text", fake_complete)

        async def snapshot():
            async with SessionLocal() as s:
                rows = (await s.execute(select(Message).where(Message.conversation_id == child).order_by(Message.seq))).scalars().all()
                return [(m.id, m.text, m.tool_calls) for m in rows]

        before = await snapshot()
        root_ctx = ToolContext(root, tmp_path, _noop, depth=0, root_id="", tz="UTC")
        out = await agents.send_message({"to": child, "text": "what is it doing?", "kind": "question"}, root_ctx)
        assert out.startswith("message sent (id=")
        question_id = out[len("message sent (id="):-1]
        await asyncio.wait_for(answer_started.wait(), 5)

        # the tool is still running; the side call is waiting; the answer is not posted yet
        assert not run.done and not run.cancel.is_set() and not run.urgent.is_set()
        async with SessionLocal() as s:
            assert (await s.execute(select(AgentMessage).where(AgentMessage.to_id == root))).scalars().all() == []

        system, prompt = prompts[0]
        assert system == side.SYSTEM and "NOT_KNOWN" in system
        assert "STILL RUNNING" in prompt and "read_file" in prompt and "data.txt" in prompt

        release_answer.set()
        tasks = list(agents._SIDE_TASKS)
        await asyncio.wait_for(asyncio.gather(*tasks), 5)

        async with SessionLocal() as s:
            rows = (await s.execute(select(AgentMessage).where(AgentMessage.to_id == root))).scalars().all()
            assert len(rows) == 1
            assert rows[0].from_id == child and rows[0].kind == "info" and rows[0].reply_to == question_id
            assert rows[0].text == "It is reading data.txt."
            usages = (await s.execute(select(Usage).where(Usage.conversation_id == child, Usage.purpose == "side_question"))).scalars().all()
            assert len(usages) == 1 and usages[0].input_tokens == 12 and usages[0].output_tokens == 4

        assert await snapshot() == before, "the side answer writes nothing to the target history"
        assert run.events == [] and not run.done and not run.cancel.is_set() and not run.urgent.is_set()
        assert agent.MANAGER.pair_messages[tuple(sorted((root, child)))] == 1

        release_tool.set()
        await asyncio.wait_for(tool_task, 5)

    _run_db(scenario)
    _reset_manager()


@NEEDS_DB
def test_not_known_tells_asker_and_posts_question_to_target_mailbox(monkeypatch, tmp_path):
    _reset_manager()

    async def scenario():
        root, child, _mc = await _seed_pair()
        async with SessionLocal() as s:
            s.add(Message(conversation_id=child, role="user", text="TASK: inspect"))
            s.add(Message(conversation_id=child, role="assistant", text="still looking"))
            await s.commit()
        run = _active_run(child)

        async def fake_complete(spec, system, prompt):
            return "NOT_KNOWN", {"input": 7, "output": 2, "cached": 0}

        monkeypatch.setattr(side, "complete_text", fake_complete)
        root_ctx = ToolContext(root, tmp_path, _noop, depth=0, root_id="", tz="UTC")
        out = await agents.send_message({"to": child, "text": "is the report done?", "kind": "question"}, root_ctx)
        question_id = out[len("message sent (id="):-1]
        await asyncio.wait_for(asyncio.gather(*list(agents._SIDE_TASKS)), 5)

        async with SessionLocal() as s:
            to_root = (await s.execute(select(AgentMessage).where(AgentMessage.to_id == root))).scalars().all()
            assert len(to_root) == 1
            assert to_root[0].from_id == child and to_root[0].kind == "info" and to_root[0].reply_to == question_id
            assert "not known" in to_root[0].text.lower()
            to_child = (await s.execute(select(AgentMessage).where(AgentMessage.to_id == child, AgentMessage.from_id == root))).scalars().all()
            assert len(to_child) == 1
            assert to_child[0].kind == "question" and to_child[0].text == "is the report done?"
            assert to_child[0].delivered_at is None
            usages = (await s.execute(select(Usage).where(Usage.conversation_id == child, Usage.purpose == "side_question"))).scalars().all()
            assert len(usages) == 1 and usages[0].input_tokens == 7 and usages[0].output_tokens == 2
        assert not run.urgent.is_set(), "a question from the parent must never set urgent"

    _run_db(scenario)
    _reset_manager()


@NEEDS_DB
def test_parent_question_never_interrupts_or_skips_running_child_tools(monkeypatch, tmp_path):
    _reset_manager()

    async def scenario():
        root, child, _mc = await _seed_pair()
        async with SessionLocal() as s:
            s.add(Message(conversation_id=child, role="user", text="TASK: read two files"))
            await s.commit()
            msg = Message(conversation_id=child, role="assistant", text="", tool_calls=[
                {"id": "c1", "name": "read_file", "args": {"path": "a"}, "status": "pending"},
                {"id": "c2", "name": "read_file", "args": {"path": "b"}, "status": "pending"},
            ])
            s.add(msg)
            await s.commit()
            mid = msg.id

        run = _active_run(child)
        started, release = asyncio.Event(), asyncio.Event()
        ran = []

        async def slow_read(a, _c):
            ran.append(a["path"])
            started.set()
            await release.wait()
            return f"content of {a['path']}"

        tool = Tool("read_file", "read a file", {"type": "object", "properties": {"path": {"type": "string"}}}, slow_read, "read", "builtin", None)
        monkeypatch.setattr(agent, "visible_tools", lambda _rc: {tool.name: tool})
        monkeypatch.setattr(agent, "emit_event", _noop)
        tctx = ToolContext(child, tmp_path, run.emit, kind="agent")
        rc = SimpleNamespace(run=run, conv_id=child, rules={}, tctx=tctx, headless=True, task_run_id=None, only_tools=None,
                             call=False, conv=None)
        calls = [
            {"id": "c1", "name": "read_file", "args": {"path": "a"}, "status": "pending"},
            {"id": "c2", "name": "read_file", "args": {"path": "b"}, "status": "pending"},
        ]
        state = {"history": [{"role": "assistant", "tool_calls": calls, "_msg_id": mid}], "pending": calls,
                 "iterations": 1, "tokens": 0, "stop": None}
        tool_task = asyncio.create_task(agent.run_tools(state, {"configurable": {"rc": rc}}))
        await asyncio.wait_for(started.wait(), 5)

        async def fake_complete(spec, system, prompt):
            return "NOT_KNOWN", {"input": 1, "output": 1, "cached": 0}

        monkeypatch.setattr(side, "complete_text", fake_complete)
        root_ctx = ToolContext(root, tmp_path, _noop, depth=0, root_id="", tz="UTC")
        await agents.send_message({"to": child, "text": "which file first?", "kind": "question"}, root_ctx)
        await asyncio.wait_for(asyncio.gather(*list(agents._SIDE_TASKS)), 5)

        async with SessionLocal() as s:
            queued = (await s.execute(select(AgentMessage).where(AgentMessage.to_id == child, AgentMessage.kind == "question"))).scalars().all()
            assert len(queued) == 1 and queued[0].delivered_at is None
        assert not run.urgent.is_set(), "a question from the parent must never set urgent"
        assert not tool_task.done(), "the running read tool keeps running"

        release.set()
        out = await asyncio.wait_for(tool_task, 5)
        assert out["stop"] is None
        assert ran == ["a", "b"], "the pending second call runs; nothing is skipped"
        assert calls[0]["result"] == "content of a" and calls[0]["is_error"] is False
        assert calls[1]["result"] == "content of b" and calls[1]["is_error"] is False

    _run_db(scenario)
    _reset_manager()


@NEEDS_DB
def test_side_answer_error_is_posted_to_asker_and_never_crashes(monkeypatch, tmp_path):
    _reset_manager()

    async def scenario():
        root, child, _mc = await _seed_pair()
        async with SessionLocal() as s:
            s.add(Message(conversation_id=child, role="user", text="TASK: inspect"))
            await s.commit()
        _active_run(child)

        async def fake_complete(spec, system, prompt):
            raise ProviderError("provider down")

        monkeypatch.setattr(side, "complete_text", fake_complete)
        root_ctx = ToolContext(root, tmp_path, _noop, depth=0, root_id="", tz="UTC")
        out = await agents.send_message({"to": child, "text": "status?", "kind": "question"}, root_ctx)
        question_id = out[len("message sent (id="):-1]
        await asyncio.wait_for(asyncio.gather(*list(agents._SIDE_TASKS)), 5)

        async with SessionLocal() as s:
            rows = (await s.execute(select(AgentMessage).where(AgentMessage.to_id == root))).scalars().all()
            assert len(rows) == 1
            assert rows[0].text == "could not answer: ProviderError"
            assert rows[0].from_id == child and rows[0].kind == "info" and rows[0].reply_to == question_id

    _run_db(scenario)
    _reset_manager()
