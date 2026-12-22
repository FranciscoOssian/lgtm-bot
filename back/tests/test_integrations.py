"""Provider-agnostic integration domain (no network, no DB): JSON catalog adapter, multi-provider discovery/suggestion,
connection snapshots, remote tool search/load/execute and the Composio adapter against a fake HTTP/SDK."""
import asyncio
import json
from contextlib import asynccontextmanager
from types import SimpleNamespace

import httpx

from app import registry
from app.integrations import base, composio, service
from app.integrations.json_provider import JsonCatalog
from app.tools import builtin
from app.tools.base import ToolContext


def _entry(eid, name, *, cat="files", auth="oauth", official=True, tools=("search_files", "read"), **extra):
    return {"id": eid, "name": name, "tagline": f"{name} tagline", "description": f"{name} description", "category": cat, "official": official,
            "publisher": {"name": name, "url": f"https://{eid}.com"}, "tools": list(tools), "links": {},
            "connect": {"transport": "http", "url": f"https://mcp.{eid}.com/mcp", "auth": auth, **extra}}


def _fake_registry(entries, by_id=None):
    items = list(entries)
    by_id = by_id if by_id is not None else {e["id"]: e for e in items}

    class FakeRegistry:
        def __init__(self):
            self.items = items
            self.by_id = by_id
            self.state = "ready"
            self.error = None

        def kick(self, force=False):
            pass

        def search(self, q="", category=None, limit=60):
            q = q.strip().lower()
            hits = [e for e in self.items if not q or q in (e["name"] + " " + e["tagline"] + " " + " ".join(e["tools"])).lower()]
            return hits[:limit], len(hits)

    return FakeRegistry()


def test_canonical_key_normalizes_provider_names_and_aliases():
    assert base.norm_key("Google Drive") == "google-drive"
    assert base.norm_key("google_drive") == "google-drive"
    assert base.norm_key("google-drive-drivemcp") == "google-drive"
    assert base.norm_key("Notion") == "notion"
    assert base.norm_key("") == "other"


def test_json_catalog_adapts_registry_entries(tmp_path, monkeypatch):
    fake = _fake_registry([_entry("notion", "Notion", cat="notes", auth="oauth")])
    monkeypatch.setattr(registry, "cache", fake)
    cat = JsonCatalog()
    assert cat.configured() and cat.status().state == "ready"
    offers = asyncio.run(cat.search("notion", 5))
    assert len(offers) == 1
    o = offers[0]
    assert o.provider == "json" and o.provider_ref == "notion" and o.connection_provider == "mcp"
    assert o.integration_key == "notion" and o.auth_kind == "oauth" and o.signin
    assert asyncio.run(cat.get("notion")).name == "Notion"
    assert asyncio.run(cat.get("missing")) is None


def test_multi_provider_search_groups_duplicates_and_suggest_excludes_connected(tmp_path, monkeypatch):
    from app.integrations.base import IntegrationOffer

    fake_json = _fake_registry([_entry("notion", "Notion", cat="notes"), _entry("gmail", "Gmail", cat="mail")])
    monkeypatch.setattr(registry, "cache", fake_json)

    class FakeComposio:
        id = "composio"
        name = "Composio"

        def configured(self):
            return True

        def status(self):
            return base.ProviderStatus("composio", "Composio", True, "ready")

        async def search(self, query, limit=5):
            if "notion" in query.lower():
                return [IntegrationOffer(integration_key="notion", name="Notion", provider="composio", provider_ref="notion",
                                         connection_provider="composio", auth_kind="composio_link", signin=True)]
            return []

        async def get(self, ref):
            return None

    monkeypatch.setitem(service.CATALOGS, "composio", FakeComposio())
    monkeypatch.setattr(service, "_wanted_ids", lambda: ["json", "composio"])

    offers = asyncio.run(service.search_integrations("notion", limit=10))
    assert {o.provider for o in offers} == {"json", "composio"}
    cards = asyncio.run(service.suggest("notion", set(), 3))
    assert len(cards) == 1 and cards[0]["integration_key"] == "notion"
    # the API schema requires these top-level fields (response validation would 500 without them)
    from app.schemas import IntegrationItem
    item = IntegrationItem.model_validate(cards[0])
    assert item.connection_provider == "mcp" and item.auth_kind == "oauth"
    assert {p["provider"] for p in cards[0]["providers"]} == {"json", "composio"}
    assert cards[0]["providers"][0]["provider"] == "json"     # deterministic provider order (json first)
    # each provider option keeps its own visual metadata (icon/category/publisher), not the grouped card's first offer
    assert cards[0]["providers"][0]["icon"] is None and cards[0]["providers"][0]["publisher"] == "Notion"
    assert cards[0]["providers"][1]["category"] == "other" and cards[0]["providers"][1]["auth_kind"] == "composio_link"
    # connected integrations are not suggested again
    assert asyncio.run(service.suggest("notion", {"notion"}, 3)) == []


def test_mcp_out_keeps_provider_identity_separate(monkeypatch):
    """A Composio connection keeps its toolkit/icon/category in provider_ref and never claims the JSON catalog_id."""
    from app.routes.data import mcp_out

    fake = _fake_registry([{**_entry("figma", "Figma", cat="design"), "icon": "https://json.example/figma.png"}])
    monkeypatch.setattr(registry, "cache", fake)
    composio_row = SimpleNamespace(
        id="c1", slug="composio-figma", name="Figma", description="", transport="composio", command=None, args=[], url=None,
        env_enc=None, enabled=True, status="connected", last_error=None, tools_cache=[], tool_policy={},
        catalog_id="figma", provider="composio", integration_key="figma",
        provider_ref={"toolkit": "figma", "icon": "https://composio.example/figma.png", "category": "design", "tools_count": 12},
    )
    out = mcp_out(composio_row)
    assert out["catalog_id"] is None and out["provider_ref"] == "figma"
    assert out["icon"] == "https://composio.example/figma.png" and out["category"] == "design"
    json_row = SimpleNamespace(
        id="j1", slug="figma", name="Figma", description="", transport="http", command=None, args=[], url="https://mcp.figma.com/mcp",
        env_enc=None, enabled=True, status="connected", last_error=None, tools_cache=[], tool_policy={},
        catalog_id="figma", provider="mcp", integration_key="figma", provider_ref={},
    )
    out = mcp_out(json_row, {"signed_in": True, "client": "dynamic"})
    assert out["catalog_id"] == "figma" and out["provider_ref"] == "figma"
    assert out["icon"] == "https://json.example/figma.png" and out["category"] == "design"


def test_snapshot_is_provider_neutral_and_filters_denied_tools():
    row = SimpleNamespace(
        id="c1", slug="composio-notion", name="Notion", description="Notes", provider="composio",
        provider_ref={"toolkit": "notion", "tools_count": 42}, integration_key="notion",
        transport="composio", command=None, args=[], url=None, env_enc=None,
        tools_cache=[{"name": "search", "description": "Search", "schema": {}, "readonly": True},
                     {"name": "delete", "description": "Delete", "schema": {}, "readonly": False}],
        tool_policy={"delete": "deny"}, enabled=True, status="connected", catalog_id="notion",
    )
    snap = service.snapshot(row)
    assert snap["provider"] == "composio" and snap["provider_ref"]["toolkit"] == "notion"
    assert snap["integration_key"] == "notion" and snap["tool_count"] == 42
    assert [t["name"] for t in snap["tools_cache"]] == ["search"]
    assert service.connected_integration_keys({"x": snap}) == {"notion"}


def test_remote_tool_search_load_and_execute_dispatch_to_adapter(tmp_path, monkeypatch):
    calls = []

    class FakeAdapter:
        id = "composio"

        async def search_tools(self, conn, query, limit):
            calls.append(("search", conn["slug"], query, limit))
            return [base.ToolSummary("NOTION_CREATE_PAGE", "Create a page")]

        async def load_tools(self, conn, names):
            calls.append(("load", conn["slug"], tuple(names)))
            return [base.ToolDef("NOTION_CREATE_PAGE", "Create a page", {"type": "object", "properties": {"title": {"type": "string"}}}, False)]

        async def execute(self, conn, tool, args, timeout, output_limit):
            calls.append(("execute", conn["slug"], tool, args))
            return "created"

    monkeypatch.setitem(service.CONNECTIONS, "composio", FakeAdapter())
    conn = {"id": "c1", "slug": "composio-notion", "name": "Notion", "description": "Notes", "provider": "composio",
            "provider_ref": {"toolkit": "notion", "tools_count": 12}, "integration_key": "notion",
            "tools_cache": [], "tool_policy": {}, "transport": "composio"}

    async def emit(_e):
        pass

    ctx = ToolContext("conv", tmp_path, emit, mcp_servers={"composio-notion": conn})

    # search: local cache empty -> remote adapter search returns a callable full name
    out = asyncio.run(builtin.mcp_search_tools({"query": "create page"}, ctx))
    assert "mcp__composio-notion__NOTION_CREATE_PAGE" in out and "Create a page" in out
    assert not ctx.active_tools

    # load: schema comes from the adapter, activation cap/order rules still apply
    out = asyncio.run(builtin.mcp_load_tools({"server": "composio-notion", "tools": ["NOTION_CREATE_PAGE"]}, ctx))
    assert "activated 1 tool" in out
    assert list(ctx.active_tools) == ["mcp__composio-notion__NOTION_CREATE_PAGE"]
    assert ctx.tool_defs["mcp__composio-notion__NOTION_CREATE_PAGE"]["schema"]["properties"]["title"]["type"] == "string"

    tools = {t.name: t for t in builtin.mcp_tools_for(ctx)}
    tool = tools["mcp__composio-notion__NOTION_CREATE_PAGE"]
    assert tool.source == "mcp:composio-notion" and tool.access == "exec"
    result = asyncio.run(tool.handler({"title": "Hi"}, ctx))
    assert result == "created"
    assert ("execute", "composio-notion", "NOTION_CREATE_PAGE", {"title": "Hi"}) in calls


# ------------------------------------------------------------------ Composio adapter (fake HTTP + fake SDK session)

def _setup_composio(monkeypatch, handler, snapshot=None):
    composio.reset_cache()
    monkeypatch.setattr(composio, "api_key", lambda: "test-key")
    monkeypatch.setattr(composio, "transport", httpx.MockTransport(handler))
    if snapshot is not None:
        monkeypatch.setattr(composio, "SNAPSHOT_FILE", snapshot)

    async def fake_state():
        return {"user_id": "user-1", "session_id": "sess-1"}

    monkeypatch.setattr(composio, "_load_state", fake_state)
    monkeypatch.setattr(composio, "_save_state", lambda state: asyncio.sleep(0))


def test_composio_catalog_search_and_get_are_adapted_and_cached(monkeypatch, tmp_path):
    hits = []

    def handler(req: httpx.Request):
        hits.append(str(req.url))
        assert req.headers["x-api-key"] == "test-key"
        if req.url.path.endswith("/toolkits/notion"):
            return httpx.Response(200, json={"slug": "notion", "name": "Notion", "meta": {"description": "Pages and databases", "categories": [{"slug": "notes"}], "tools_count": 17, "logo": "https://x/logo.png"}})
        assert req.url.params.get("search") == "notion"
        return httpx.Response(200, json={"items": [{"slug": "notion", "name": "Notion", "meta": {"description": "Pages and databases", "categories": [{"slug": "notes"}], "tools_count": 17}}]})

    _setup_composio(monkeypatch, handler, tmp_path / "composio-registry.json")
    offers = asyncio.run(composio.search_toolkits("notion", 5))
    assert len(offers) == 1
    o = offers[0]
    assert o.provider == "composio" and o.provider_ref == "notion" and o.integration_key == "notion"
    assert o.auth_kind == "composio_link" and o.signin and o.category == "notes"
    # second call is served from the TTL cache
    n = len(hits)
    assert asyncio.run(composio.search_toolkits("notion", 5))[0].provider_ref == "notion"
    assert len(hits) == n
    got = asyncio.run(composio.get_toolkit("notion"))
    assert got.name == "Notion" and got.raw["meta"]["tools_count"] == 17


def test_composio_tool_search_load_and_execute_use_session(monkeypatch, tmp_path):
    calls = []

    class FakeSession:
        async def search(self, *, query):
            calls.append(("search", query))
            return {"tools": [
                {"slug": "NOTION_CREATE_PAGE", "description": "Create a page in Notion", "toolkit": "notion"},
                {"slug": "SLACK_SEND_MESSAGE", "description": "Send Slack message", "toolkit": "slack"},
            ]}

        async def execute(self, tool_slug, *, arguments=None):
            calls.append(("execute", tool_slug, arguments))
            return SimpleNamespace(result_type="completed", data={"id": "page-1", "title": arguments.get("title")})

    @asynccontextmanager
    async def fake_with_session():
        yield FakeSession()

    monkeypatch.setattr(composio, "_with_session", fake_with_session)

    def handler(req: httpx.Request):
        assert req.url.path.endswith("/tools/NOTION_CREATE_PAGE")
        return httpx.Response(200, json={"slug": "NOTION_CREATE_PAGE", "description": "Create a page in Notion",
                                         "toolkit": {"slug": "notion", "name": "Notion"},
                                         "input_parameters": {"type": "object", "properties": {"title": {"type": "string"}}}, "tags": ["readOnlyHint"]})

    _setup_composio(monkeypatch, handler, tmp_path / "composio-registry.json")
    conn = {"slug": "composio-notion", "provider": "composio", "provider_ref": {"toolkit": "notion"}, "tools_cache": [], "tool_policy": {}}

    summaries = asyncio.run(composio.search_tools(conn, "create page", 5))
    assert [s.name for s in summaries] == ["NOTION_CREATE_PAGE"]      # other toolkits are filtered out
    assert summaries[0].description == "Create a page in Notion"
    defs = asyncio.run(composio.load_tools(conn, ["NOTION_CREATE_PAGE"]))
    assert defs[0].name == "NOTION_CREATE_PAGE" and defs[0].readonly is True
    assert defs[0].schema["properties"]["title"]["type"] == "string"
    out = asyncio.run(composio.execute(conn, "NOTION_CREATE_PAGE", {"title": "Hi"}, 10, 2000))
    assert json.loads(out) == {"id": "page-1", "title": "Hi"}
    assert ("execute", "NOTION_CREATE_PAGE", {"title": "Hi"}) in calls


def test_composio_connect_link_and_status(monkeypatch, tmp_path):
    state = {"status": "initiated", "id": "ca_1"}

    def handler(req: httpx.Request):
        if req.method == "GET" and req.url.path.endswith("/connected_accounts"):
            assert req.url.params.get("user_id") == "user-1" and req.url.params.get("toolkit_slug") == "notion"
            items = [] if state["status"] == "initiated" else [{"id": state["id"], "status": "ACTIVE"}]
            return httpx.Response(200, json={"items": items})
        raise AssertionError(f"unexpected {req.method} {req.url}")

    class FakeSession:
        async def authorize(self, toolkit, **kw):
            assert toolkit == "notion" and kw.get("callback_url") == "https://app.example/oauth/callback"
            return SimpleNamespace(redirect_url="https://composio.dev/link/abc")

    @asynccontextmanager
    async def fake_with_session():
        yield FakeSession()

    monkeypatch.setattr(composio, "_with_session", fake_with_session)
    _setup_composio(monkeypatch, handler, tmp_path / "composio-registry.json")

    res = asyncio.run(composio.start_connect("notion", "conn-1", "https://app.example/oauth/callback"))
    assert res.status == "pending" and res.redirect_url == "https://composio.dev/link/abc" and res.pending_id
    pending = asyncio.run(composio.finish_connect(res.pending_id))
    assert pending.status == "pending"
    state["status"] = "active"
    done = asyncio.run(composio.finish_connect(res.pending_id))
    assert done.status == "connected" and done.metadata["connected_account_id"] == "ca_1"
    # an expired/unknown pending id is a clean error, not an exception
    assert asyncio.run(composio.finish_connect("nope")).status == "error"


def test_composio_snapshot_is_built_once_then_serves_search_and_categories(tmp_path, monkeypatch):
    calls = []

    def handler(req: httpx.Request):
        calls.append(req.url.path)
        if req.url.path.endswith("/toolkits/categories"):
            return httpx.Response(200, json={"items": [{"slug": "design", "name": "Design"}, {"slug": "notes", "name": "Notes"}]})
        if req.url.path.endswith("/toolkits"):
            if req.url.params.get("cursor") == "p2":
                return httpx.Response(200, json={"items": [{"slug": "notion", "name": "Notion", "app": "Notion",
                                                             "meta": {"description": "Pages and databases", "categories": [{"slug": "notes"}], "tools_count": 17}}],
                                                   "next_cursor": None})
            return httpx.Response(200, json={"items": [{"slug": "figma", "name": "Figma", "app": "Figma",
                                                         "meta": {"description": "Design tool", "logo": "https://x/figma.png", "categories": [{"slug": "design"}], "tools_count": 12}}],
                                               "next_cursor": "p2"})
        raise AssertionError(f"unexpected {req.url}")

    snap_file = tmp_path / "composio-registry.json"
    _setup_composio(monkeypatch, handler, snap_file)
    cat = composio.ComposioCatalog()
    offers = asyncio.run(cat.search("figma", 5))
    assert [o.name for o in offers] == ["Figma"]
    assert offers[0].provider_ref == "figma" and offers[0].icon == "https://x/figma.png"
    assert snap_file.is_file() and json.loads(snap_file.read_text())["schema"] == composio.SNAPSHOT_SCHEMA
    n = len(calls)
    # snapshot exists: no more API calls for search, get or categories
    assert asyncio.run(cat.search("notion", 5))[0].name == "Notion"
    assert asyncio.run(cat.get("figma")).name == "Figma"
    cats = asyncio.run(cat.categories())
    assert {c["id"]: c["count"] for c in cats} == {"design": 1, "notes": 1}
    assert asyncio.run(cat.search("", 5, category="design"))[0].name == "Figma"
    assert len(calls) == n
    # reset process cache; it reads the saved file, still no API call
    composio.reset_cache()
    assert asyncio.run(composio.ComposioCatalog().search("figma", 5))[0].name == "Figma"
    assert len(calls) == n


def test_multi_registry_merges_sources_and_categories(tmp_path, monkeypatch):
    from app import registry as regmod

    def reg(entries, cats):
        return {"schema": regmod.SCHEMA, "categories": cats, "entries": entries}

    def ent(i, name, cat):
        return {"id": i, "name": name, "tagline": name, "description": name, "category": cat, "official": True,
                "publisher": {"name": name}, "tools": ["search"], "links": {},
                "connect": {"transport": "http", "url": f"https://mcp.{i}.com/mcp", "auth": "oauth"}}

    files = {"https://a.example/registry.json": reg([ent("notion", "Notion", "notes")], {"notes": "Notes"}),
             "https://b.example/registry.json": reg([ent("drive", "Google Drive", "files")], {"files": "Files"})}
    monkeypatch.setattr(regmod, "cache_file_for", lambda url: tmp_path / (url.split("//")[1].split(".")[0] + ".json"))
    for url, body in files.items():
        regmod.cache_file_for(url).write_text(json.dumps(body))
    monkeypatch.setenv("REGISTRY_URL", "")
    m = regmod.MultiRegistry()
    m.configure(list(files))
    assert {e["id"] for e in m.items} == {"notion", "drive"}
    assert {"notes", "files"}.issubset(set(m.categories)) and m.state == "ready"
    assert [e["id"] for e in m.search("drive")[0]] == ["drive"]
    assert [e["id"] for e in m.search("", "notes")[0]] == ["notion"]
    assert len(m.source_configs()) == 2 and all(s["entries"] == 1 for s in m.source_configs())
    # duplicate ids across registries keep the first source
    files["https://b.example/registry.json"] = reg([ent("notion", "Notion duplicate", "notes"), ent("drive", "Google Drive", "files")], {"files": "Files"})
    regmod.cache_file_for("https://b.example/registry.json").write_text(json.dumps(files["https://b.example/registry.json"]))
    m.configure(list(files))
    assert len([e for e in m.items if e["id"] == "notion"]) == 1
