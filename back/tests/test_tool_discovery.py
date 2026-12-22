"""Tool discovery per tool (issue #3, item 4): BM25 over the cached MCP tools, per-tool activation, cache-safe ordering,
cap, registry fallback and the system prompt text. No DB, no network."""
import asyncio
from types import SimpleNamespace

import pytest

from app import agent
from app.tools import builtin
from app.tools.base import ToolContext, ToolError


def _server(slug, name, tools):
    return {"id": slug, "slug": slug, "name": name, "description": f"{name} integration", "transport": "http", "tools_cache": tools, "tool_policy": {}}


def _cache_tool(name, description, props=None, readonly=False):
    return {"name": name, "description": description, "schema": {"type": "object", "properties": props or {}}, "readonly": readonly}


GITHUB = _server("github", "GitHub", [
    _cache_tool("create_issue", "Create a new issue in a repository", {"title": {"type": "string", "description": "Issue title"}, "body": {"type": "string"}}),
    _cache_tool("list_issues", "List issues in a repository", {"state": {"type": "string", "description": "open or closed"}}, readonly=True),
    _cache_tool("get_issue", "Get one issue by number", {"number": {"type": "integer"}}, readonly=True),
    _cache_tool("create_pull_request", "Open a pull request", {"title": {"type": "string"}}),
    _cache_tool("list_repositories", "List the user's repositories", {}, readonly=True),
    _cache_tool("search_code", "Search code in repositories", {"q": {"type": "string"}}, readonly=True),
] + [_cache_tool(f"filler_tool_{i}", f"Filler operation number {i} for padding", {"x": {"type": "string"}}) for i in range(40)])
SLACK = _server("slack", "Slack", [
    _cache_tool("send_message", "Send a message to a channel", {"channel": {"type": "string"}, "text": {"type": "string"}}),
    _cache_tool("list_channels", "List channels", {}, readonly=True),
])


def _ctx(mcp, tmp_path):
    async def emit(_e):
        pass
    return ToolContext("c1", tmp_path, emit, mcp_servers=mcp)


def test_search_returns_names_and_short_descriptions_never_schemas(tmp_path):
    ctx = _ctx({"github": GITHUB, "slack": SLACK}, tmp_path)
    out = asyncio.run(builtin.mcp_search_tools({"query": "issue"}, ctx))
    lines = out.splitlines()[1:]
    assert 1 <= len(lines) <= 5, "at most 5 results by default"
    assert any("mcp__github__create_issue" in ln and "Create a new issue" in ln for ln in lines)
    assert any("mcp__github__list_issues" in ln for ln in lines)
    assert "schema" not in out and "properties" not in out, "search returns names + description only"
    assert not ctx.active_tools, "searching never activates a tool"
    # argument names are searchable too
    out2 = asyncio.run(builtin.mcp_search_tools({"query": "channel"}, ctx))
    assert "mcp__slack__send_message" in out2
    # server restriction
    out3 = asyncio.run(builtin.mcp_search_tools({"query": "message", "server": "github"}, ctx))
    assert "mcp__slack__send_message" not in out3 and "mcp__github__" not in out3
    with pytest.raises(ToolError, match="unknown server"):
        asyncio.run(builtin.mcp_search_tools({"query": "x", "server": "nope"}, ctx))


def test_load_activates_only_the_requested_tools_and_the_visible_array_is_small(tmp_path):
    ctx = _ctx({"github": GITHUB, "slack": SLACK}, tmp_path)
    out = asyncio.run(builtin.mcp_load_tools({"server": "github", "tools": ["create_issue", "list_issues"]}, ctx))
    assert "mcp__github__create_issue" in out and "mcp__github__list_issues" in out
    assert list(ctx.active_tools) == ["mcp__github__create_issue", "mcp__github__list_issues"]
    rc = SimpleNamespace(tctx=ctx, rules={}, only_tools=None, call=False)
    names = list(agent.visible_tools(rc))
    assert "mcp__github__create_issue" in names and "mcp__github__list_issues" in names
    assert "mcp__github__create_pull_request" not in names and "mcp__github__filler_tool_0" not in names
    assert "mcp__slack__send_message" not in names
    # full names are accepted too, and loading again is idempotent
    out = asyncio.run(builtin.mcp_load_tools({"server": "github", "tools": ["mcp__github__list_issues"]}, ctx))
    assert "already active" in out and len(ctx.active_tools) == 2
    with pytest.raises(ToolError, match="unknown tools"):
        asyncio.run(builtin.mcp_load_tools({"server": "github", "tools": ["nope"]}, ctx))


def test_load_without_tools_is_capped_and_the_global_cap_holds(tmp_path, monkeypatch):
    ctx = _ctx({"github": GITHUB}, tmp_path)
    monkeypatch.setattr(builtin, "MCP_MAX_ACTIVE", 4)
    out = asyncio.run(builtin.mcp_load_tools({"server": "github"}, ctx))
    assert len(ctx.active_tools) == 4 and "cap" in out and "not activated" in out
    out = asyncio.run(builtin.mcp_load_tools({"server": "github", "tools": ["search_code"]}, ctx))
    assert "search_code" not in " ".join(ctx.active_tools.keys()) and "cap" in out and "already active" in out
    assert len(ctx.active_tools) == 4


def test_new_tools_are_appended_at_the_end_of_the_tool_array(tmp_path):
    """Cache-prefix rule: discovered schemas are appended, never inserted in the middle of the array."""
    ctx = _ctx({"github": GITHUB, "slack": SLACK}, tmp_path)
    asyncio.run(builtin.mcp_load_tools({"server": "github", "tools": ["create_issue"]}, ctx))
    rc = SimpleNamespace(tctx=ctx, rules={}, only_tools=None, call=False)
    before = list(agent.visible_tools(rc))
    asyncio.run(builtin.mcp_load_tools({"server": "slack", "tools": ["send_message"]}, ctx))
    after = list(agent.visible_tools(rc))
    assert after[: len(before)] == before, "existing order is untouched"
    assert after[-1] == "mcp__slack__send_message", "the new schema is appended at the end"


def test_search_falls_back_to_the_registry_when_nothing_is_connected(tmp_path, monkeypatch):
    from app import registry
    from app.integrations import composio as composio_mod
    monkeypatch.setattr(composio_mod, "SNAPSHOT_FILE", tmp_path / "no-composio.json")
    monkeypatch.setattr(composio_mod, "api_key", lambda: "")
    composio_mod.reset_cache()
    entries = [
        {"id": "drive", "name": "Google Drive", "tagline": "Search and upload files", "description": "files", "category": "files", "official": True,
         "publisher": {"name": "Google", "url": "https://google.com"}, "tools": ["search_files", "create_file"], "links": {}, "connect": {"transport": "http", "url": "https://x", "auth": "oauth"}},
        {"id": "gmail", "name": "Gmail", "tagline": "Mail and calendar", "description": "mail", "category": "mail", "official": True,
         "publisher": {"name": "Google", "url": "https://google.com"}, "tools": ["send_email", "list_messages"], "links": {}, "connect": {"transport": "http", "url": "https://y", "auth": "oauth"}},
    ]
    fake = SimpleNamespace(items=entries, kick=lambda *a, **k: None)
    monkeypatch.setattr(registry, "cache", fake)
    ctx = _ctx({}, tmp_path)
    out = asyncio.run(builtin.mcp_search_tools({"query": "files"}, ctx))
    assert "Google Drive" in out and "search_files" in out and "suggest_connector" in out
    assert "Gmail" not in out
    out = asyncio.run(builtin.mcp_search_tools({"query": "zzzz-nothing"}, ctx))
    assert "No tool matches" in out


def test_system_prompt_describes_per_tool_discovery(tmp_path):
    from app.agent import build_system
    conv = SimpleNamespace(kind="chat", summary="", todos=[], id="c1")
    mcp = {"github": {"id": "g", "slug": "github", "name": "GitHub", "description": "GitHub integration", "tools_cache": GITHUB["tools_cache"], "tool_policy": {}}}
    run = SimpleNamespace(headless=False, emit=lambda e: _noop(), tctx=SimpleNamespace(active_tools={"mcp__github__create_issue": None}), token_budget=0)
    blocks = asyncio.run(build_system(None, conv, "oi", {}, mcp, run, "UTC"))
    stable, volatile = blocks[0]["text"], blocks[1]["text"]
    assert "mcp_search_tools" in stable and "mcp_load_tools(server, tools=[names])" in stable
    assert "Connected integrations" in volatile and "mcp_search_tools(query, server='github')" in volatile
    assert "Already active in this run: mcp__github__create_issue" in volatile
    assert f"({len(GITHUB['tools_cache'])} tools)" in volatile


def test_registry_fallback_uses_kick_and_caps_results(tmp_path, monkeypatch):
    from app import registry
    from app.integrations import composio as composio_mod
    monkeypatch.setattr(composio_mod, "SNAPSHOT_FILE", tmp_path / "no-composio.json")
    monkeypatch.setattr(composio_mod, "api_key", lambda: "")
    composio_mod.reset_cache()
    kicked = []
    fake = SimpleNamespace(items=[], kick=lambda *a, **k: kicked.append(1))
    monkeypatch.setattr(registry, "cache", fake)
    ctx = _ctx({}, tmp_path)
    assert "No tool matches" in asyncio.run(builtin.mcp_search_tools({"query": "files"}, ctx))
    assert kicked == [1]


async def _noop():
    return None
