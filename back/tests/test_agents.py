"""Subagents (phase 2): hidden child conversations, spawn limits, reports and approvals.

No-DB tests cover the prompt/context isolation and the harness rules; DB tests need DATABASE_URL.
"""
import asyncio
import os
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app import agent, mailbox, main, runtime
from app.db import SessionLocal, engine, init_db
from app.models import AgentMessage, Conversation, Memory, Message, Usage, uid
from app.routes import chat
from app.routes import data as data_routes
from app.tools import agents
from app.tools.base import Tool, ToolContext, ToolError

NEEDS_DB = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs a database (set DATABASE_URL)")


async def _noop(*_a, **_k):
    return None


def _run_db(fn):
    async def go():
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


def _patch_agent(monkeypatch, stream_chat_fn, visible=None):
    mc = SimpleNamespace(label="fake", model_id="fake-1", price_in=0, price_out=0, price_cached=0)
    prov = SimpleNamespace(name="fake")

    async def fake_route_model(s, conv, text, model_id):
        return "m1", {}

    async def fake_spec_for(s, mid):
        return mc, prov, None

    async def noop(*a, **k):
        return None

    monkeypatch.setattr(agent, "route_model", fake_route_model)
    monkeypatch.setattr(agent, "spec_for", fake_spec_for)
    monkeypatch.setattr(agent, "stream_chat", stream_chat_fn)
    monkeypatch.setattr(agent, "maybe_extract", noop)
    monkeypatch.setattr(agent, "maybe_summarize", noop)
    if visible is not None:
        monkeypatch.setattr(agent, "visible_tools", visible)


def _fake_tool(name, handler):
    return Tool(name, "test tool", {"type": "object", "properties": {}}, handler, "internal", "builtin", None)


# ------------------------------------------------------------------ unit 01: data and context

def test_agent_system_excludes_memory_profile_and_parent_context():
    class NoQuery:
        async def execute(self, *a, **k):
            raise AssertionError("an agent prompt must not query memory")

    conv = SimpleNamespace(kind="agent", summary="PARENT-SUMMARY-SECRET", todos=[{"content": "PARENT-TODO-SECRET", "status": "pending"}], id="child")
    run = SimpleNamespace(headless=True, token_budget=0, tctx=None)
    mcp = {"github": {"slug": "github", "name": "GitHub", "description": "SECRET-INTEGRATION-DESC", "tools_cache": []}}
    blocks = asyncio.run(agent.build_system(NoQuery(), conv, "SECRET-PARENT-HISTORY", {"web": "allow"}, mcp, run, "UTC"))
    text = "\n".join(b["text"] for b in blocks)
    assert agent.AGENT_SYSTEM in text
    assert "already loaded" in agent.AGENT_SYSTEM
    assert "User's local time:" in text
    for secret in ("PARENT-SUMMARY-SECRET", "PARENT-TODO-SECRET", "SECRET-PARENT-HISTORY", "SECRET-INTEGRATION-DESC",
                   "<user_profile>", "<relevant_memories>", "Connected integrations"):
        assert secret not in text


@NEEDS_DB
def test_child_system_and_history_never_include_parent_memory_profile_or_history():
    async def scenario():
        await init_db()
        suffix = uid()
        secrets = [f"SECRET-PROFILE-{suffix}", f"SECRET-MEMORY-{suffix}", f"SECRET-PARENT-HISTORY-{suffix}"]
        created = []
        try:
            async with SessionLocal() as s:
                p1 = Memory(kind="profile", text=secrets[0])
                p2 = Memory(kind="semantic", text=secrets[1])
                parent = Conversation(id=f"parent-{suffix}", title="Parent", kind="chat")
                s.add_all([p1, p2, parent])
                await s.commit()
                s.add(Message(conversation_id=parent.id, role="user", text=secrets[2]))
                child = Conversation(id=f"child-{suffix}", title="Child", kind="agent", parent_id=parent.id, root_id=parent.id,
                                     depth=1, agent_status="running", agent_config={})
                s.add(child)
                await s.commit()
                s.add(Message(conversation_id=child.id, role="user", text=f"TASK:\nCHILD-TASK-{suffix}"))
                await s.commit()
                created = [parent.id, child.id, p1.id, p2.id]
                blocks = await agent.build_system(s, child, secrets[1], {}, {}, None, "UTC")
                system = "\n".join(b["text"] for b in blocks)
                hist = await agent.load_history(s, child, 24_000)
                hist_text = "\n".join(str(m) for m in hist)
                for secret in secrets:
                    assert secret not in system
                    assert secret not in hist_text
                assert f"CHILD-TASK-{suffix}" in hist_text
                assert len(hist) == 1
        finally:
            async with SessionLocal() as s:
                for mid in created[2:]:
                    m = await s.get(Memory, mid)
                    if m:
                        await s.delete(m)
                for cid in created[:2]:
                    c = await s.get(Conversation, cid)
                    if c:
                        await s.delete(c)
                await s.commit()

    async def go():
        try:
            await scenario()
        finally:
            await engine.dispose()

    asyncio.run(go())


# ------------------------------------------------------------------ unit 02: spawn

def test_spawn_agent_rejects_depth_unknown_and_non_mcp(tmp_path):
    ctx = ToolContext("c1", tmp_path, _noop, depth=2)
    with pytest.raises(ToolError, match="depth"):
        asyncio.run(agents.spawn_agent({"title": "t", "task": "x", "context": "y"}, ctx))
    ctx = ToolContext("c1", tmp_path, _noop, depth=0, mcp_servers={})
    with pytest.raises(ToolError, match="unknown or disconnected"):
        asyncio.run(agents.spawn_agent({"title": "t", "task": "x", "context": "y", "integrations": ["nope"]}, ctx))
    ctx = ToolContext("c1", tmp_path, _noop, depth=0, mcp_servers={
        "comp": {"provider": "composio", "tools_cache": []},
        "empty": {"provider": "mcp", "tools_cache": []},
    })
    for slug in ("comp", "empty"):
        with pytest.raises(ToolError, match="cannot be delegated"):
            asyncio.run(agents.spawn_agent({"title": "t", "task": "x", "context": "y", "integrations": [slug]}, ctx))


@NEEDS_DB
def test_spawn_agent_creates_child_and_starts_run(monkeypatch, tmp_path):
    async def scenario():
        root = f"root-{uid()}"
        async with SessionLocal() as s:
            s.add(Conversation(id=root, kind="chat", title="Root"))
            await s.commit()
        calls = []

        async def fake_start_run(*a, **k):
            calls.append((a, k))
            return SimpleNamespace()

        monkeypatch.setattr(runtime, "start_run", fake_start_run)
        ctx = ToolContext(root, tmp_path, _noop, depth=0, root_id="", model_id="m1", tz="America/Fortaleza")
        out = await agents.spawn_agent({"title": "Research", "task": "do it", "context": "facts", "integrations": []}, ctx)
        assert calls == [((out, "TASK:\ndo it\n\nCONTEXT:\nfacts"), {"headless": True, "model_id": "m1", "tz": "America/Fortaleza"})]
        async with SessionLocal() as s:
            c = await s.get(Conversation, out)
            assert c.kind == "agent" and c.parent_id == root and c.root_id == root and c.depth == 1
            assert c.agent_status == "running" and c.title == "Research" and c.agent_config == {"integrations": []}

    _run_db(scenario)


@NEEDS_DB
def test_spawn_agent_rejects_concurrent_limit(monkeypatch, tmp_path):
    async def scenario():
        root = f"root-{uid()}"
        async with SessionLocal() as s:
            s.add(Conversation(id=root, kind="chat", title="Root"))
            for i in range(4):
                s.add(Conversation(kind="agent", title=f"A{i}", parent_id=root, root_id=root, depth=1, agent_status="running"))
            await s.commit()
        ctx = ToolContext(root, tmp_path, _noop)
        with pytest.raises(ToolError, match="concurrent"):
            await agents.spawn_agent({"title": "t", "task": "x", "context": "y"}, ctx)

    _run_db(scenario)


@NEEDS_DB
def test_spawn_agent_rejects_tree_total_limit(monkeypatch, tmp_path):
    async def scenario():
        root = f"root-{uid()}"
        async with SessionLocal() as s:
            s.add(Conversation(id=root, kind="chat", title="Root"))
            for i in range(12):
                s.add(Conversation(kind="agent", title=f"A{i}", parent_id=root, root_id=root, depth=1, agent_status="done"))
            await s.commit()
        ctx = ToolContext(root, tmp_path, _noop)
        with pytest.raises(ToolError, match="too many agents in this tree"):
            await agents.spawn_agent({"title": "t", "task": "x", "context": "y"}, ctx)

    _run_db(scenario)


@NEEDS_DB
def test_spawn_agent_rejects_tree_token_budget(monkeypatch, tmp_path):
    async def scenario():
        root = f"root-{uid()}"
        async with SessionLocal() as s:
            s.add(Conversation(id=root, kind="chat", title="Root"))
            s.add(Usage(provider="p", model="m", conversation_id=root, input_tokens=1_600_000, cached_tokens=0, output_tokens=0))
            await s.commit()
        ctx = ToolContext(root, tmp_path, _noop)
        with pytest.raises(ToolError, match="token budget"):
            await agents.spawn_agent({"title": "t", "task": "x", "context": "y"}, ctx)

    _run_db(scenario)


def test_visible_tools_hides_agent_tools_by_depth_and_kind(tmp_path):
    def rc(kind, depth, integrations=None):
        tctx = SimpleNamespace(active_tools={}, mcp_servers={}, kind=kind, depth=depth, agent_integrations=integrations or [])
        return SimpleNamespace(rules={}, only_tools=None, call=False, tctx=tctx)

    def names(kind, depth, integrations=None):
        return set(agent.visible_tools(rc(kind, depth, integrations)))

    three = {"spawn_agent", "list_agents", "stop_agent"}
    assert three <= names("chat", 0)
    assert "spawn_agent" in names("agent", 1)
    assert not (three & names("agent", 2))
    assert not (three & names("task", 0))
    assert not (three & names("draft", 0))
    hidden = {"ask_user", "end_call", "suggest_connector", "save_memory", "update_memory", "invalidate_memory",
              "schedule_task", "update_task", "delete_task", "follow_up", "notify_user"}
    assert not (hidden & names("agent", 1))
    assert {"mcp_search_tools", "mcp_load_tools"} <= names("agent", 1)
    assert not ({"mcp_search_tools", "mcp_load_tools"} & names("agent", 1, ["github"]))


def test_spawn_agent_description_documents_preloaded_integrations():
    from app.tools import builtin
    t = next(t for t in builtin.BUILTIN if t.name == "spawn_agent")
    assert "preloaded" in t.description and "must not ask" in t.description
    assert "preloaded" in t.schema["properties"]["integrations"]["description"]


def test_start_run_preloads_all_agent_integration_tools_above_cap(monkeypatch, tmp_path):
    tools_cache = [{"name": f"tool_{i}", "description": f"Tool {i}", "schema": {"type": "object", "properties": {}}, "readonly": i % 2 == 0}
                   for i in range(40)]
    row = SimpleNamespace(id="g", slug="github", name="GitHub", description="GitHub integration", provider="mcp", provider_ref={},
                          integration_key="github", transport="http", command=None, args=[], url="https://x", env_enc=None,
                          tools_cache=tools_cache, tool_policy={}, enabled=True, status="connected")
    conv = SimpleNamespace(id="agent-c1", kind="agent", title="Agent", summary="", summary_upto_seq=0, todos=[], active_tools={},
                           model_config_id=None, updated_at=None, depth=1, root_id="root-c1", agent_config={"integrations": ["github"]})
    captured = {}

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
            return conv if _id == conv.id else None

        async def execute(self, _q):
            class R:
                def scalars(self):
                    class S:
                        def all(self):
                            return [row]
                    return S()
            return R()

    async def fake_route_model(s, c, text, model_id):
        return "m1", {}

    async def fake_spec_for(s, mid):
        return SimpleNamespace(label="m"), SimpleNamespace(), None

    async def fake_build_system(s, c, user_text, rules, mcp, run, tz, active=None):
        return [{"text": "s", "cache": True}, {"text": "", "cache": False}]

    async def fake_load_history(s, c, budget):
        return []

    async def fake_execute(rc, history):
        captured["rc"] = rc

    monkeypatch.setattr(agent, "SessionLocal", lambda: FakeSession())
    monkeypatch.setattr(agent, "get_settings", lambda: SimpleNamespace(run_token_budget=1000, history_token_budget=1000, max_iterations=10,
                                                                       workspace=tmp_path, tool_output_limit=20_000, tool_timeout_s=60,
                                                                       run_timeout_s=60, max_agent_depth=2))
    monkeypatch.setattr(agent, "route_model", fake_route_model)
    monkeypatch.setattr(agent, "spec_for", fake_spec_for)
    async def fake_rules(s):
        return {}

    async def fake_setting(s, k):
        return {}

    monkeypatch.setattr(agent, "get_rules", fake_rules)
    monkeypatch.setattr(agent, "get_setting", fake_setting)
    monkeypatch.setattr(agent, "emit_event", _noop)
    monkeypatch.setattr(agent, "build_system", fake_build_system)
    monkeypatch.setattr(agent, "load_history", fake_load_history)
    monkeypatch.setattr(agent, "_execute", fake_execute)
    agent.MANAGER.runs.clear()
    agent.MANAGER.by_conv.clear()
    try:
        async def go():
            run = await agent.start_run("agent-c1", "TASK")
            await run.task
            return run

        asyncio.run(go())
    finally:
        agent.MANAGER.runs.clear()
        agent.MANAGER.by_conv.clear()
    rc = captured["rc"]
    assert len(rc.tctx.active_tools) == 40 and len(rc.tctx.tool_defs) == 40
    assert "mcp__github__tool_39" in rc.tctx.active_tools
    visible = agent.visible_tools(rc)
    assert all(f"mcp__github__tool_{i}" in visible for i in range(40))


@NEEDS_DB
def test_stop_agent_rejects_grandchild_and_cancels_subtree(monkeypatch, tmp_path):
    async def scenario():
        root, child_id, grand_id = f"root-{uid()}", f"child-{uid()}", f"grand-{uid()}"
        async with SessionLocal() as s:
            s.add_all([
                Conversation(id=root, kind="chat", title="Root"),
                Conversation(id=child_id, kind="agent", title="Child", parent_id=root, root_id=root, depth=1, agent_status="running"),
                Conversation(id=grand_id, kind="agent", title="Grand", parent_id=child_id, root_id=root, depth=2, agent_status="running"),
            ])
            await s.commit()
        ctx = ToolContext(root, tmp_path, _noop)
        with pytest.raises(ToolError, match="direct child"):
            await agents.stop_agent({"agent_id": grand_id}, ctx)
        async with SessionLocal() as s:
            assert (await s.get(Conversation, grand_id)).agent_status == "running"
        run_child, run_grand = agent.Run(child_id, True), agent.Run(grand_id, True)
        agent.MANAGER.runs.clear()
        agent.MANAGER.by_conv.clear()
        agent.MANAGER.runs[run_child.id], agent.MANAGER.by_conv[child_id] = run_child, run_child.id
        agent.MANAGER.runs[run_grand.id], agent.MANAGER.by_conv[grand_id] = run_grand, run_grand.id
        try:
            out = await agents.stop_agent({"agent_id": child_id}, ctx)
            assert "stopped 2" in out
            assert run_child.cancel.is_set() and run_grand.cancel.is_set()
            async with SessionLocal() as s:
                assert (await s.get(Conversation, child_id)).agent_status == "cancelled"
                assert (await s.get(Conversation, grand_id)).agent_status == "cancelled"
        finally:
            agent.MANAGER.runs.clear()
            agent.MANAGER.by_conv.clear()

    _run_db(scenario)


# ------------------------------------------------------------------ unit 03: report and lifecycle

def test_agent_report_is_saved_to_workspace_when_long_and_fallback_when_empty(tmp_path):
    run = agent.Run("child-long", True)
    run.stop_reason = "completed"
    run.final_text = "A" * 9000
    out = agent._agent_report(run, "child-long", tmp_path)
    rel = "agent_reports/child-long.md"
    assert rel in out and "A" * 1000 in out
    assert (tmp_path / rel).read_text("utf-8") == "A" * 9000
    run2 = agent.Run("child-short", True)
    run2.stop_reason = "error"
    run2.error_detail = "boom"
    assert agent._agent_report(run2, "child-short", tmp_path) == "Agent stopped: error (boom)"


@NEEDS_DB
def test_idle_parent_is_woken_once_and_pushes_answer(monkeypatch, tmp_path):
    _reset_manager()
    pushes = []
    monkeypatch.setattr(agent, "push_notification", lambda *a, **k: pushes.append(a))

    async def scenario():
        root, child_id = f"root-{uid()}", f"child-{uid()}"
        async with SessionLocal() as s:
            s.add(Conversation(id=root, kind="chat", title="Root chat"))
            s.add(Conversation(id=child_id, kind="agent", title="Worker", parent_id=root, root_id=root, depth=1, agent_status="running"))
            await s.commit()
        calls = []

        async def fake_stream(spec, system, messages, tools):
            calls.append(list(messages))
            texts = [str(m.get("text", "")) for m in messages]
            answer = "Root answer" if any(t.startswith("<agent_message") for t in texts) else "Child report"
            yield {"type": "text", "delta": answer}
            yield {"type": "usage", "input": 1, "output": 1, "cached": 0}

        _patch_agent(monkeypatch, fake_stream)
        child_run = await agent.start_run(child_id, "TASK: do it", headless=True, model_id="m1", tz="UTC")
        await asyncio.wait_for(child_run.task, 5)
        assert child_run.stop_reason == "completed"
        parent_run = agent.MANAGER.runs[agent.MANAGER.by_conv[root]]
        await asyncio.wait_for(parent_run.task, 5)
        async with SessionLocal() as s:
            c = await s.get(Conversation, child_id)
            assert c.agent_status == "done"
            msgs = (await s.execute(select(AgentMessage).where(AgentMessage.to_id == root))).scalars().all()
            assert len(msgs) == 1 and msgs[0].from_id == child_id and msgs[0].delivered_at is not None
            assert "Child report" in msgs[0].text
            rows = (await s.execute(select(Message).where(Message.conversation_id == root).order_by(Message.seq))).scalars().all()
            assert any(r.role == "assistant" and r.text == "Root answer" for r in rows)
        root_calls = [c for c in calls if any(str(m.get("text", "")).startswith("<agent_message") for m in c)]
        assert len(root_calls) == 1
        assert pushes == [("Root chat", "Root answer", f"/c/{root}")]

    _run_db(scenario)


@NEEDS_DB
def test_busy_parent_receives_report_at_next_round(monkeypatch, tmp_path):
    _reset_manager()
    pushes = []
    monkeypatch.setattr(agent, "push_notification", lambda *a, **k: pushes.append(a))

    async def scenario():
        root, child_id = f"root-{uid()}", f"child-{uid()}"
        async with SessionLocal() as s:
            s.add(Conversation(id=root, kind="main", title="Main thread"))
            s.add(Conversation(id=child_id, kind="agent", title="Worker", parent_id=root, root_id=root, depth=1, agent_status="running"))
            await s.commit()
        started, release = asyncio.Event(), asyncio.Event()

        async def slow_handler(_args, _ctx):
            started.set()
            await release.wait()
            return "slow done"

        calls = []

        async def fake_stream(spec, system, messages, tools):
            calls.append(list(messages))
            texts = [str(m.get("text", "")) for m in messages]
            if any(t.startswith("TASK:") for t in texts):
                yield {"type": "text", "delta": "Child report"}
            elif not any(m.get("tool_calls") for m in messages if m.get("role") == "assistant"):
                yield {"type": "tool_call", "id": "c1", "name": "slow", "args": {}}
            else:
                yield {"type": "text", "delta": "Root answer"}
            yield {"type": "usage", "input": 1, "output": 1, "cached": 0}

        _patch_agent(monkeypatch, fake_stream, visible=lambda rc: {"slow": _fake_tool("slow", slow_handler)})
        parent_run = await agent.start_run(root, "start")
        await asyncio.wait_for(started.wait(), 5)
        child_run = await agent.start_run(child_id, "TASK: do it", headless=True, model_id="m1", tz="UTC")
        await asyncio.wait_for(child_run.task, 5)
        async with SessionLocal() as s:
            msgs = (await s.execute(select(AgentMessage).where(AgentMessage.to_id == root))).scalars().all()
            assert len(msgs) == 1 and msgs[0].delivered_at is None
        assert agent.MANAGER.by_conv.get(root) == parent_run.id
        release.set()
        await asyncio.wait_for(parent_run.task, 5)
        async with SessionLocal() as s:
            msgs = (await s.execute(select(AgentMessage).where(AgentMessage.to_id == root))).scalars().all()
            assert len(msgs) == 1 and msgs[0].delivered_at is not None
        root_calls = [c for c in calls if any(str(m.get("text", "")).startswith("start") or str(m.get("text", "")).startswith("<agent_message") for m in c)]
        assert len(root_calls) == 2, "one tool round + one round after the report; no extra run"
        assert any(str(m.get("text", "")).startswith("<agent_message") for m in root_calls[-1])
        assert pushes == [("Main thread", "Root answer", "/chat")]

    _run_db(scenario)


@NEEDS_DB
def test_parent_with_running_grandchild_does_not_report_early(monkeypatch, tmp_path):
    _reset_manager()
    monkeypatch.setattr(agent, "push_notification", lambda *a, **k: None)

    async def scenario():
        root, child_id, grand_id = f"root-{uid()}", f"child-{uid()}", f"grand-{uid()}"
        async with SessionLocal() as s:
            s.add(Conversation(id=root, kind="chat", title="Root"))
            s.add(Conversation(id=child_id, kind="agent", title="Child", parent_id=root, root_id=root, depth=1, agent_status="running"))
            s.add(Conversation(id=grand_id, kind="agent", title="Grand", parent_id=child_id, root_id=root, depth=2, agent_status="running"))
            await s.commit()

        async def fake_stream(spec, system, messages, tools):
            yield {"type": "text", "delta": "Child report"}
            yield {"type": "usage", "input": 1, "output": 1, "cached": 0}

        _patch_agent(monkeypatch, fake_stream)
        run1 = await agent.start_run(child_id, "TASK: first", headless=True, model_id="m1", tz="UTC")
        await asyncio.wait_for(run1.task, 5)
        async with SessionLocal() as s:
            assert (await s.get(Conversation, child_id)).agent_status == "running"
            msgs = (await s.execute(select(AgentMessage).where(AgentMessage.to_id == root))).scalars().all()
            assert msgs == []
        assert agent.MANAGER.by_conv.get(root) is None
        async with SessionLocal() as s:
            g = await s.get(Conversation, grand_id)
            g.agent_status = "done"
            await s.commit()
        run2 = await agent.start_run(child_id, "TASK: second", headless=True, model_id="m1", tz="UTC")
        await asyncio.wait_for(run2.task, 5)
        parent_run = agent.MANAGER.runs[agent.MANAGER.by_conv[root]]
        await asyncio.wait_for(parent_run.task, 5)
        async with SessionLocal() as s:
            assert (await s.get(Conversation, child_id)).agent_status == "done"
            msgs = (await s.execute(select(AgentMessage).where(AgentMessage.to_id == root))).scalars().all()
            assert len(msgs) == 1 and msgs[0].from_id == child_id

    _run_db(scenario)


@NEEDS_DB
def test_cancelled_child_reports_nothing(monkeypatch, tmp_path):
    async def scenario():
        root, child_id = f"root-{uid()}", f"child-{uid()}"
        async with SessionLocal() as s:
            s.add(Conversation(id=root, kind="chat", title="Root"))
            s.add(Conversation(id=child_id, kind="agent", title="Child", parent_id=root, root_id=root, depth=1, agent_status="running"))
            await s.commit()
        run = agent.Run(child_id, True)
        run.stop_reason = "cancelled"
        rc = SimpleNamespace(conv_id=child_id, run=run, tctx=SimpleNamespace(workspace=tmp_path, kind="agent"))
        await agent._finish_agent(rc, run, False)
        async with SessionLocal() as s:
            assert (await s.get(Conversation, child_id)).agent_status == "cancelled"
            msgs = (await s.execute(select(AgentMessage).where(AgentMessage.to_id == root))).scalars().all()
            assert msgs == []

    _run_db(scenario)


@NEEDS_DB
def test_restart_marks_running_agents_failed_and_reports_to_parent():
    async def scenario():
        root, child_id = f"root-{uid()}", f"child-{uid()}"
        async with SessionLocal() as s:
            s.add(Conversation(id=root, kind="chat", title="Root"))
            s.add(Conversation(id=child_id, kind="agent", title="Child", parent_id=root, root_id=root, depth=1, agent_status="running"))
            await s.commit()
        _reset_manager()
        await main._fail_running_agents()
        async with SessionLocal() as s:
            assert (await s.get(Conversation, child_id)).agent_status == "failed"
            msgs = (await s.execute(select(AgentMessage).where(AgentMessage.to_id == root))).scalars().all()
            assert len(msgs) == 1 and msgs[0].from_id == child_id
        assert agent.MANAGER.active(root) is None, "startup must not start runs"

    _run_db(scenario)


@NEEDS_DB
def test_deleting_root_cancels_and_deletes_descendants():
    async def scenario():
        root, child_id, grand_id = f"root-{uid()}", f"child-{uid()}", f"grand-{uid()}"
        async with SessionLocal() as s:
            s.add_all([
                Conversation(id=root, kind="chat", title="Root"),
                Conversation(id=child_id, kind="agent", title="Child", parent_id=root, root_id=root, depth=1, agent_status="running"),
                Conversation(id=grand_id, kind="agent", title="Grand", parent_id=child_id, root_id=root, depth=2, agent_status="running"),
            ])
            await s.commit()
        run_child, run_grand = agent.Run(child_id, True), agent.Run(grand_id, True)
        _reset_manager()
        agent.MANAGER.runs[run_child.id], agent.MANAGER.by_conv[child_id] = run_child, run_child.id
        agent.MANAGER.runs[run_grand.id], agent.MANAGER.by_conv[grand_id] = run_grand, run_grand.id
        async with SessionLocal() as s:
            await chat.delete_conversation(root, s)
        assert run_child.cancel.is_set() and run_grand.cancel.is_set()
        async with SessionLocal() as s:
            for cid in (root, child_id, grand_id):
                assert await s.get(Conversation, cid) is None
        _reset_manager()

    _run_db(scenario)


# ------------------------------------------------------------------ unit 04: approvals

@NEEDS_DB
def test_child_approval_is_listed_under_root_and_approving_resumes_child(monkeypatch, tmp_path):
    _reset_manager()
    agent.PENDING.clear()
    monkeypatch.setattr(agent, "push_notification", lambda *a, **k: None)

    async def scenario():
        root, child_id = f"root-{uid()}", f"child-{uid()}"
        async with SessionLocal() as s:
            s.add(Conversation(id=root, kind="chat", title="Root"))
            s.add(Conversation(id=child_id, kind="agent", title="Worker", parent_id=root, root_id=root, depth=1, agent_status="running"))
            await s.commit()
        ran = []
        child_rounds = []

        async def bash_handler(args, _ctx):
            ran.append(args["command"])
            return "ran"

        async def fake_stream(spec, system, messages, tools):
            texts = [str(m.get("text", "")) for m in messages]
            if any(t.startswith("<agent_message") for t in texts):
                yield {"type": "text", "delta": "Root reply"}
            elif any(t.startswith("TASK:") for t in texts):
                has_tool_result = any(m.get("role") == "assistant" and any(c.get("result") is not None for c in m.get("tool_calls") or []) for m in messages)
                child_rounds.append(has_tool_result)
                if not has_tool_result:
                    yield {"type": "tool_call", "id": "ap1", "name": "bash", "args": {"command": "echo hi"}}
                else:
                    yield {"type": "text", "delta": "Child done"}
            else:
                yield {"type": "text", "delta": "Other"}
            yield {"type": "usage", "input": 1, "output": 1, "cached": 0}

        _patch_agent(monkeypatch, fake_stream, visible=lambda rc: {
            "bash": Tool("bash", "test tool", {"type": "object", "properties": {}}, bash_handler, "exec", "builtin", None)
        })
        child_run = await agent.start_run(child_id, "TASK: do it", headless=True, model_id="m1", tz="UTC")
        for _ in range(200):
            if "ap1" in agent.PENDING:
                break
            await asyncio.sleep(0.01)
        entry = agent.PENDING["ap1"]
        assert entry["conversation_id"] == root
        assert entry["name"] == "bash"
        assert entry["run_id"] == child_run.id
        assert entry["reason"] == "Agent: Worker."
        async with SessionLocal() as s:
            listed = await data_routes.approvals(s)
        item = next(x for x in listed if x["id"] == "ap1")
        assert item["conversation_id"] == root and item["title"] == "Root" and item["where"] == f"/c/{root}"
        assert item["reason"] == "Agent: Worker."
        await chat.approve(child_run.id, "ap1", chat.Approval(decision="allow"))
        await asyncio.wait_for(child_run.task, 5)
        assert ran == ["echo hi"]
        assert child_run.final_text == "Child done"
        assert child_rounds == [False, True]
        parent_run = agent.MANAGER.runs[agent.MANAGER.by_conv[root]]
        await asyncio.wait_for(parent_run.task, 5)
        async with SessionLocal() as s:
            assert (await s.get(Conversation, child_id)).agent_status == "done"
        assert "ap1" not in agent.PENDING

    _run_db(scenario)
    agent.PENDING.clear()


# ------------------------------------------------------------------ no_reply reproduction

@NEEDS_DB
def test_no_reply_not_marked_when_queued_message_starts_follow_up(monkeypatch, tmp_path):
    _reset_manager()
    monkeypatch.setattr(agent, "push_notification", lambda *a, **k: None)

    async def scenario():
        root = f"root-{uid()}"
        async with SessionLocal() as s:
            s.add(Conversation(id=root, kind="chat", title="Root"))
            await s.commit()
        first_started, release = asyncio.Event(), asyncio.Event()
        calls = []

        async def fake_stream(spec, system, messages, tools):
            calls.append(list(messages))
            if len(calls) == 1:
                yield {"type": "reasoning", "delta": "thinking only"}
                first_started.set()
                await release.wait()
            else:
                yield {"type": "text", "delta": "Normal reply"}
            yield {"type": "usage", "input": 1, "output": 1, "cached": 0}

        _patch_agent(monkeypatch, fake_stream)
        run = await agent.start_run(root, "start")
        await asyncio.wait_for(first_started.wait(), 5)
        from app.routes import chat
        res = await chat.send_message(root, chat.MsgIn(text="tudo bem com vc ?"))
        assert res == {"run_id": run.id}
        release.set()
        await asyncio.wait_for(run.task, 5)
        follow = agent.MANAGER.runs[agent.MANAGER.by_conv[root]]
        assert follow.id != run.id
        await asyncio.wait_for(follow.task, 5)
        async with SessionLocal() as s:
            rows = (await s.execute(select(Message).where(Message.conversation_id == root, Message.role == "assistant").order_by(Message.seq))).scalars().all()
        assert rows[0].text == ""
        assert (rows[0].usage or {}).get("stop") != "no_reply"
        assert any(r.text == "Normal reply" for r in rows)

    _run_db(scenario)


@NEEDS_DB
def test_queued_message_between_tool_round_and_answer_shape(monkeypatch, tmp_path):
    _reset_manager()
    monkeypatch.setattr(agent, "push_notification", lambda *a, **k: None)

    async def scenario():
        root = f"root-{uid()}"
        async with SessionLocal() as s:
            s.add(Conversation(id=root, kind="chat", title="Root"))
            await s.commit()
        started, release = asyncio.Event(), asyncio.Event()

        async def slow_handler(_a, _c):
            started.set()
            await release.wait()
            return "slow done"

        async def fake_stream(spec, system, messages, tools):
            has_tool_result = any(m.get("role") == "assistant" and any(c.get("result") is not None for c in m.get("tool_calls") or []) for m in messages)
            if not has_tool_result:
                yield {"type": "tool_call", "id": "c1", "name": "slow", "args": {}}
            else:
                yield {"type": "text", "delta": "Normal reply"}
            yield {"type": "usage", "input": 1, "output": 1, "cached": 0}

        _patch_agent(monkeypatch, fake_stream, visible=lambda rc: {"slow": _fake_tool("slow", slow_handler)})
        run = await agent.start_run(root, "start")
        await asyncio.wait_for(started.wait(), 5)
        from app.routes import chat
        res = await chat.send_message(root, chat.MsgIn(text="tudo bem com vc ?"))
        assert res == {"run_id": run.id}
        release.set()
        await asyncio.wait_for(run.task, 5)
        async with SessionLocal() as s:
            rows = (await s.execute(select(Message).where(Message.conversation_id == root).order_by(Message.seq))).scalars().all()
        assert [(r.role, r.text) for r in rows] == [("user", "start"), ("assistant", ""), ("user", "tudo bem com vc ?"), ("assistant", "Normal reply")]
        first_assistant = rows[1]
        assert first_assistant.tool_calls
        assert (first_assistant.usage or {}).get("stop") is None
        assert (first_assistant.usage or {}).get("input", 0) > 0
        # This exact shape makes Turn.tsx line 88 synthesize "no_reply" for the first turn.
        assert any(r.role == "assistant" and r.text == "Normal reply" for r in rows)

    _run_db(scenario)


# ------------------------------------------------------------------ cancellation and end-of-run report tests

@NEEDS_DB
def test_cancelled_root_keeps_agent_report_pending_and_delivers_user_message(monkeypatch, tmp_path):
    _reset_manager()
    monkeypatch.setattr(agent, "push_notification", lambda *a, **k: None)

    async def scenario():
        root = f"root-{uid()}"
        async with SessionLocal() as s:
            s.add(Conversation(id=root, kind="chat", title="Root"))
            await s.commit()
        started, release = asyncio.Event(), asyncio.Event()

        async def slow_handler(_a, _c):
            started.set()
            await release.wait()
            return "late"

        async def fake_stream(spec, system, messages, tools):
            yield {"type": "tool_call", "id": "c1", "name": "slow", "args": {}}
            yield {"type": "usage", "input": 1, "output": 1, "cached": 0}

        _patch_agent(monkeypatch, fake_stream, visible=lambda rc: {"slow": _fake_tool("slow", slow_handler)})
        run = await agent.start_run(root, "start")
        await asyncio.wait_for(started.wait(), 5)
        await mailbox.post(root, "agent report text", from_id=f"child-{uid()}")
        await mailbox.post(root, "user queued")
        run.cancel.set()
        await asyncio.wait_for(run.task, 5)
        assert run.stop_reason == "cancelled"
        async with SessionLocal() as s:
            rows = (await s.execute(select(AgentMessage).where(AgentMessage.to_id == root).order_by(AgentMessage.seq))).scalars().all()
            by_text = {r.text: r for r in rows}
            assert by_text["agent report text"].delivered_at is None
            assert by_text["user queued"].delivered_at is not None
            msgs = (await s.execute(select(Message).where(Message.conversation_id == root).order_by(Message.seq))).scalars().all()
            assert any(m.role == "user" and m.text == "user queued" for m in msgs)
            assert not any(m.role == "agent_message" for m in msgs)
        assert agent.MANAGER.active(root) is None

    _run_db(scenario)


@NEEDS_DB
def test_cancelled_grandchild_finishes_waiting_parent_and_reports(monkeypatch, tmp_path):
    _reset_manager()
    starts = []

    async def fake_start_run(*a, **k):
        starts.append((a, k))
        return SimpleNamespace(received_agent_report=False)

    monkeypatch.setattr(agent, "start_run", fake_start_run)

    async def scenario():
        root, child, grand = f"root-{uid()}", f"child-{uid()}", f"grand-{uid()}"
        async with SessionLocal() as s:
            s.add_all([
                Conversation(id=root, kind="chat", title="Root"),
                Conversation(id=child, kind="agent", title="Child", parent_id=root, root_id=root, depth=1, agent_status="running"),
                Conversation(id=grand, kind="agent", title="Grand", parent_id=child, root_id=root, depth=2, agent_status="running"),
            ])
            await s.commit()
            s.add(Message(conversation_id=child, role="assistant", text="Parent report", usage={"input": 1, "output": 1}))
            await s.commit()
        run = agent.Run(grand, True)
        run.stop_reason = "cancelled"
        rc = SimpleNamespace(conv_id=grand, run=run, tctx=SimpleNamespace(workspace=tmp_path, kind="agent"), tz="UTC")
        await agent._finish_agent(rc, run, False)
        async with SessionLocal() as s:
            assert (await s.get(Conversation, grand)).agent_status == "cancelled"
            assert (await s.get(Conversation, child)).agent_status == "done"
            msgs = (await s.execute(select(AgentMessage).where(AgentMessage.to_id == root))).scalars().all()
            assert len(msgs) == 1 and msgs[0].from_id == child and "Parent report" in msgs[0].text
        assert starts and starts[0][0] == (root, "Parent report") and starts[0][1].get("add_user") is False

    _run_db(scenario)


@NEEDS_DB
def test_root_finishing_last_model_call_with_child_report_pending_starts_follow_up(monkeypatch, tmp_path):
    _reset_manager()
    pushes = []
    monkeypatch.setattr(agent, "push_notification", lambda *a, **k: pushes.append(a))

    async def scenario():
        root, child = f"root-{uid()}", f"child-{uid()}"
        async with SessionLocal() as s:
            s.add(Conversation(id=root, kind="chat", title="Root chat"))
            s.add(Conversation(id=child, kind="agent", title="Worker", parent_id=root, root_id=root, depth=1, agent_status="running"))
            await s.commit()
        root_started, release = asyncio.Event(), asyncio.Event()
        calls = []

        async def fake_stream(spec, system, messages, tools):
            calls.append(list(messages))
            texts = [str(m.get("text", "")) for m in messages]
            if any(t.startswith("TASK:") for t in texts):
                yield {"type": "text", "delta": "Child report"}
            elif any(t.startswith("<agent_message") for t in texts):
                yield {"type": "text", "delta": "Answer after report"}
            else:
                root_started.set()
                await release.wait()
                yield {"type": "text", "delta": "First answer"}
            yield {"type": "usage", "input": 1, "output": 1, "cached": 0}

        _patch_agent(monkeypatch, fake_stream)
        first = await agent.start_run(root, "start")
        await asyncio.wait_for(root_started.wait(), 5)
        child_run = await agent.start_run(child, "TASK: do it", headless=True, model_id="m1", tz="UTC")
        await asyncio.wait_for(child_run.task, 5)
        async with SessionLocal() as s:
            msgs = (await s.execute(select(AgentMessage).where(AgentMessage.to_id == root))).scalars().all()
            assert len(msgs) == 1 and msgs[0].delivered_at is None
        assert agent.MANAGER.by_conv.get(root) == first.id
        release.set()
        await asyncio.wait_for(first.task, 5)
        follow = agent.MANAGER.runs[agent.MANAGER.by_conv[root]]
        assert follow.id != first.id
        await asyncio.wait_for(follow.task, 5)
        async with SessionLocal() as s:
            msgs = (await s.execute(select(AgentMessage).where(AgentMessage.to_id == root))).scalars().all()
            assert len(msgs) == 1 and msgs[0].delivered_at is not None
            rows = (await s.execute(select(Message).where(Message.conversation_id == root, Message.role == "assistant").order_by(Message.seq))).scalars().all()
            assert [r.text for r in rows] == ["First answer", "Answer after report"]
        root_calls = [c for c in calls if any(str(m.get("text", "")).startswith("start") or str(m.get("text", "")).startswith("<agent_message") for m in c)]
        assert len(root_calls) == 2
        assert not any(str(m.get("text", "")).startswith("<agent_message") for m in root_calls[0])
        assert any(str(m.get("text", "")).startswith("<agent_message") for m in root_calls[1])
        assert pushes == [("Root chat", "Answer after report", f"/c/{root}")]

    _run_db(scenario)


# ------------------------------------------------------------------ agent task/context survive compaction

def test_agent_compaction_keeps_task_context_and_parent_info_in_every_model_call(monkeypatch):
    from app import compaction
    task_text = "TASK:\nListe as páginas do Notion.\n\nCONTEXT:\nSó páginas raiz; responda em pt-BR."
    info_text = '<agent_message from="Root" kind="info" id="i1">Novo objetivo: só as páginas compartilhadas.</agent_message>'
    conv = SimpleNamespace(id="agent-c", kind="agent", summary="", summary_upto_seq=0)
    events = []

    async def emit(ev):
        events.append(ev)

    run = SimpleNamespace(cancel=asyncio.Event(), emit=emit, usage={"input": 0, "output": 0, "cost": 0.0, "calls": 0},
                          final_text="", error_detail=None, approvals={}, headless=True, token_budget=100_000)
    rc = SimpleNamespace(run=run, conv_id="agent-c", conv=conv, rules={}, model_cfg=SimpleNamespace(label="m"), provider=SimpleNamespace(),
                         spec=None, system=[{"text": "s", "cache": True}, {"text": "", "cache": False}],
                         tctx=SimpleNamespace(active_tools=set(), mcp_servers={}, kind="agent"), max_iter=10, token_budget=100_000,
                         deadline=9e18, task_run_id=None, msg_ids={}, only_tools=None, call=False, history_budget=120, history=[],
                         compacted=0, compact_failed=0, tz="UTC")
    hist = [{"role": "user", "text": task_text, "seq": 1, "pinned": True}]
    for i in range(2, 8):
        hist.append({"role": "assistant", "text": "", "seq": i, "tool_calls": [{"id": f"c{i}", "name": "notion-fetch", "args": {"id": f"p{i}"}, "result": "r" * 400, "is_error": False}]})

    class FakeMsg:
        def __init__(self):
            self.id = "m1"
            self.usage = {}
            self.tool_calls = []

    class FakeSession:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        def add(self, m):
            m.id = "m1"

        async def commit(self):
            pass

        async def get(self, _cls, _id):
            return conv

        async def execute(self, _q):
            class R:
                def scalar_one(self):
                    return FakeMsg()
            return R()

    summary_heads = []
    model_calls = []
    delivered_once = {"done": False}

    async def fake_generate(s, conv_id, conv_, head, existing, reason):
        summary_heads.append(list(head))
        return "SUMMARY OF TOOL WORK", None

    async def fake_deliver(_cid):
        if not delivered_once["done"]:
            delivered_once["done"] = True
            return [{"role": "user", "text": info_text, "seq": 100}]
        return []

    async def fake_stream(spec, system, messages, tools):
        model_calls.append(list(messages))
        yield {"type": "text", "delta": "ok"}
        yield {"type": "usage", "input": 1, "output": 1, "cached": 0}

    async def fake_usage(*a, **k):
        return {"input": 1, "output": 1, "cached": 0, "cost": 0.0, "duration_ms": 1}

    async def fake_event(*a, **k):
        return None

    monkeypatch.setattr(agent, "SessionLocal", lambda: FakeSession())
    monkeypatch.setattr(agent, "record_usage", fake_usage)
    monkeypatch.setattr(agent, "emit_event", fake_event)
    monkeypatch.setattr(agent, "visible_tools", lambda _rc: {})
    monkeypatch.setattr(agent.mailbox, "deliver", fake_deliver)
    monkeypatch.setattr(agent, "stream_chat", fake_stream)
    monkeypatch.setattr(compaction, "generate_summary", fake_generate)

    state = {"history": hist, "pending": [], "iterations": 0, "tokens": 0, "stop": None}
    for i in range(2):
        out = asyncio.run(agent.call_model(state, {"configurable": {"rc": rc}}))
        state = {**state, "history": out["history"], "pending": out["pending"], "iterations": i + 1, "tokens": 0, "stop": out.get("stop")}

    assert rc.compacted >= 1, "the test must actually force compaction"
    assert len(model_calls) == 2
    for messages in model_calls:
        texts = [m.get("text") for m in messages]
        assert task_text in texts, "task + context must be verbatim in every model call"
        assert info_text in texts, "later parent info must survive compaction verbatim"
    for head in summary_heads:
        head_texts = [m.get("text", "") for m in head]
        assert all(task_text not in t and info_text not in t for t in head_texts)
        assert all(not m.get("pinned") for m in head)
    assert any(m.get("pinned") and m.get("text") == task_text for m in state["history"])
    assert any(m.get("pinned") and m.get("text") == info_text for m in state["history"])


@NEEDS_DB
def test_agent_load_history_keeps_pinned_task_and_parent_info_after_compaction():
    async def scenario():
        task_text = f"TASK:\nList pages {uid()}\n\nCONTEXT:\nRoot pages only"
        info_text = f'<agent_message from="Root" kind="info" id="i1">New goal {uid()}</agent_message>'
        cid = f"agent-{uid()}"
        async with SessionLocal() as s:
            conv = Conversation(id=cid, kind="agent", title="Worker", parent_id="root", root_id="root", depth=1, agent_status="running", agent_config={})
            s.add(conv)
            await s.commit()
            s.add(Message(conversation_id=cid, role="user", text=task_text))
            await s.commit()
            s.add(Message(conversation_id=cid, role="assistant", text="", tool_calls=[{"id": "c1", "name": "notion-fetch", "args": {}, "result": "x" * 5000, "is_error": False}]))
            await s.commit()
            s.add(Message(conversation_id=cid, role="agent_message", text=info_text))
            await s.commit()
            rows = (await s.execute(select(Message).where(Message.conversation_id == cid).order_by(Message.seq))).scalars().all()
            cutoff = rows[-1].seq
            s.add(Message(conversation_id=cid, role="assistant", text="", tool_calls=[{"id": "c2", "name": "notion-fetch", "args": {}, "result": "y" * 5000, "is_error": False}]))
            conv = await s.get(Conversation, cid)
            conv.summary, conv.summary_upto_seq = "old summary", cutoff
            await s.commit()
            hist = await agent.load_history(s, conv, 10)
        texts = [m["text"] for m in hist]
        assert task_text in texts and info_text in texts
        assert all(m.get("pinned") for m in hist if m["text"] in (task_text, info_text))
        assert all(not m.get("pinned") for m in hist if m["text"] not in (task_text, info_text))
        assert not any("x" * 5000 in str(m) for m in hist)

    _run_db(scenario)
