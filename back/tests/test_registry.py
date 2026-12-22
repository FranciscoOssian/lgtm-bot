"""Connector registry (no network, no DB): parsing and capping, ordering, search, download + fallback to the copy on disk."""
import asyncio
import json

import httpx
import pytest

from app.registry import SCHEMA, Registry, parse


def ent(i, name, cat="files", official=True, **connect):
    c = {"transport": "http", "url": f"https://mcp.{i}.com/mcp", "auth": "oauth", **connect}
    return {"id": i, "name": name, "tagline": f"{name} tagline", "description": "d" * 900, "category": cat, "official": official,
            "publisher": {"name": name, "url": f"https://{i}.com"}, "tools": ["search_files", "read"], "links": {"docs": "http://insecure"}, "connect": c}


def reg(*entries, popular=()):
    return {"schema": SCHEMA, "categories": {"files": "Files & docs", "mail": "Mail & calendar"}, "popular": list(popular), "entries": list(entries)}


def test_parse_caps_and_drops_unusable():
    items, cats, pop = parse(reg(ent("drive", "Drive"), ent("bad", ""), {"id": "x"}, ent("local", "Fetch", transport="stdio", url=None, command="uvx", args=["mcp-server-fetch"]),
                                 ent("odd", "Odd", cat="nope"), popular=["drive", "ghost"]))
    ids = [e["id"] for e in items]
    assert ids == ["drive", "local", "odd"]
    assert len(items[0]["description"]) == 600 and items[0]["links"]["docs"] is None     # capped; non-https links dropped
    assert items[2]["category"] == "other" and "other" in cats
    assert pop == ["drive"]
    with pytest.raises(ValueError):
        parse({"schema": "something-else", "entries": []})


def test_description_keeps_markdown_line_breaks():
    e = ent("figma", "Figma")
    e["description"] = "Inspect **Figma** files.\n\n- frames\n- comments"
    items, _cats, _pop = parse(reg(e))
    assert items[0]["description"] == "Inspect **Figma** files.\n\n- frames\n- comments"


def test_order_and_search(tmp_path):
    f = tmp_path / "registry.json"
    f.write_text(json.dumps(reg(ent("thirdparty", "Drive Sync", official=False), ent("claude-only", "Drive Claude", made_for="claude"), ent("drive", "Google Drive"),
                                ent("gmail", "Gmail", cat="mail"))))
    r = Registry(file=f)
    assert [e["id"] for e in r.items] == ["drive", "gmail", "claude-only", "thirdparty"]   # official, then made-for-another-client, then the rest
    items, total = r.search("drive")
    assert items[0]["id"] == "drive" and total == 3
    assert [e["id"] for e in r.search("", "mail")[0]] == ["gmail"]
    assert r.search("search_files")[1] == 4                                                # tools are searchable


def test_download_saves_copy_and_failure_keeps_list(tmp_path):
    f = tmp_path / "registry.json"
    body = {"v": reg(ent("drive", "Drive"))}

    def handler(req: httpx.Request):
        if req.url.path == "/bad":
            return httpx.Response(200, json={"schema": "nope"})
        if req.url.path == "/down":
            return httpx.Response(503)
        return httpx.Response(200, json=body["v"])
    r = Registry(file=f, transport=httpx.MockTransport(handler))
    assert r.state == "unset" and not r.items
    r.ui_url = "https://gist.example/raw/registry.json"
    assert asyncio.run(r.refresh()) and r.state == "ready" and f.is_file()
    assert not asyncio.run(r.refresh("https://gist.example/bad")) and SCHEMA in r.error
    assert r.items and r.items[0]["id"] == "drive"                                          # a bad file never replaces a good list
    assert not asyncio.run(r.refresh("https://gist.example/down")) and r.error == "HTTP 503" and r.items
    assert Registry(file=f).items[0]["id"] == "drive"                                       # the copy on disk survives a restart


def test_suggest_connector_tool(tmp_path, monkeypatch):
    """The agent sends a few words, gets a few words back; the card lists up to 3 matches, skipping what is already connected."""
    from app import registry as regmod
    from app.integrations import composio as composio_mod
    from app.tools.builtin import suggest_connector
    monkeypatch.setattr(composio_mod, "SNAPSHOT_FILE", tmp_path / "no-composio.json")
    monkeypatch.setattr(composio_mod, "api_key", lambda: "")
    composio_mod.reset_cache()
    f = tmp_path / "registry.json"
    f.write_text(json.dumps(reg(ent("notion", "Notion"), ent("notion-sync", "Notion Sync", official=False), ent("gmail", "Gmail", cat="mail"))))
    monkeypatch.setattr(regmod, "cache", Registry(file=f))

    class Ctx:
        mcp_servers = {"gm": {"name": "Gmail"}}
    out = json.loads(asyncio.run(suggest_connector({"need": "notion"}, Ctx())))
    assert [c["id"] for c in out["card"]] == ["notion", "notion-sync"] and out["card"][0]["official"] and out["card"][0]["signin"]
    assert "No connector" in asyncio.run(suggest_connector({"need": "gmail"}, Ctx()))      # already connected -> nothing to suggest
    assert "No connector" in asyncio.run(suggest_connector({"need": "zzz"}, Ctx()))
