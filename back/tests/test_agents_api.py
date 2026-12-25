"""The read-only agents API behind the sidebar drawer. DB tests need DATABASE_URL."""
from datetime import timedelta

import pytest
from fastapi import HTTPException
from test_side import NEEDS_DB, _reset_manager, _run_db

from app import agent, runtime
from app.db import SessionLocal
from app.models import AgentMessage, Conversation, Message, Usage, now, uid
from app.routes import agents as api


async def _tree():
    ids = {k: f"{k}-{uid()}" for k in ("root", "a", "b", "kid", "old")}
    def conv(key, parent, depth, status, **extra):
        return Conversation(id=ids[key], kind="agent", title=key, parent_id=ids[parent], root_id=ids["root"], depth=depth, agent_status=status, **extra)

    async with SessionLocal() as s:
        s.add(Conversation(id=ids["root"], kind="chat", title="Root"))
        s.add(conv("old", "root", 1, "done", updated_at=now() - timedelta(hours=1), created_at=now() - timedelta(hours=2)))
        s.add(conv("a", "root", 1, "running", todos=[{"content": "x", "status": "completed"}, {"content": "y", "status": "pending"}]))
        await s.commit()
        s.add(conv("b", "root", 1, "done"))
        s.add(conv("kid", "a", 2, "running"))
        await s.commit()
        s.add(Message(conversation_id=ids["a"], role="user", text="TASK:\nList pages\n\nCONTEXT:\nsecret context"))
        await s.commit()
        s.add(Message(conversation_id=ids["a"], role="assistant", tool_calls=[{"id": "c1", "name": "read_file", "args": {"path": "n.md" * 100}, "result": None}]))
        await s.commit()
        s.add(Message(conversation_id=ids["a"], role="agent_message", text='<agent_message from="Root" kind="info" id="1">only five</agent_message>'))
        s.add(AgentMessage(to_id=ids["a"], from_id=ids["root"], text="only five"))
        s.add(Usage(provider="p", model="m", input_tokens=100, cached_tokens=40, output_tokens=5, conversation_id=ids["a"]))
        await s.commit()
    return ids


@NEEDS_DB
def test_lists_running_and_just_finished_agents_only():
    async def go():
        ids = await _tree()
        async with SessionLocal() as s:
            rows = {r["id"]: r for r in await api.list_agents(s)}
        assert ids["old"] not in rows
        a, b, kid = rows[ids["a"]], rows[ids["b"]], rows[ids["kid"]]
        assert (a["status"], a["todos_done"], a["todos_total"], a["tokens"]) == ("running", 1, 2, 65)
        assert a["tool"]["name"] == "read_file" and len(a["tool"]["args"]["path"]) == 200
        assert a["told_at"] and a["idle"] and not a["needs_you"]
        assert b["finished_at"]
        assert len({a["shape"], b["shape"], kid["shape"]}) == 3  # every visible mascot differs
        assert kid["parent_id"] == ids["a"] and kid["root_id"] == ids["root"]

    _reset_manager()
    _run_db(go)


@NEEDS_DB
def test_needs_you_follows_the_pending_approval(monkeypatch):
    async def go():
        ids = await _tree()
        run = agent.Run(ids["a"], True)
        agent.MANAGER.runs[run.id] = run
        agent.MANAGER.by_conv[ids["a"]] = run.id
        monkeypatch.setitem(agent.PENDING, "c9", {"id": "c9", "run_id": run.id})
        async with SessionLocal() as s:
            rows = {r["id"]: r for r in await api.list_agents(s)}
        assert rows[ids["a"]]["needs_you"] and not rows[ids["a"]]["idle"]

    _reset_manager()
    _run_db(go)


@NEEDS_DB
def test_detail_shows_goal_and_steps_without_the_context():
    async def go():
        ids = await _tree()
        async with SessionLocal() as s:
            d = await api.get_agent(ids["a"], s)
        assert d["goal"] == "List pages"
        assert [(x["kind"], x["state"]) for x in d["steps"]] == [("tool", "run"), ("message", "ok")]
        assert d["steps"][1]["text"] == "only five"
        async with SessionLocal() as s:
            with pytest.raises(HTTPException):
                await api.get_agent(ids["root"], s)  # a chat is not an agent

    _reset_manager()
    _run_db(go)


@NEEDS_DB
def test_stop_tells_the_parent_and_wakes_it(monkeypatch):
    started = []

    async def fake_start_run(conv_id, *a, **k):
        started.append(conv_id)

    monkeypatch.setattr(runtime, "start_run", fake_start_run)

    async def go():
        ids = await _tree()
        assert (await api.stop(ids["a"]))["ok"]
        async with SessionLocal() as s:
            assert (await s.get(Conversation, ids["a"])).agent_status == "cancelled"
            assert (await s.get(Conversation, ids["kid"])).agent_status == "cancelled"
            assert (await s.get(Conversation, ids["b"])).agent_status == "done"
        assert started == [ids["root"]]
        with pytest.raises(HTTPException) as e:
            await api.stop(ids["b"])
        assert e.value.status_code == 409

    _reset_manager()
    _run_db(go)
