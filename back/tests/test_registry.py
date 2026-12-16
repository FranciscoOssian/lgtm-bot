"""Registry snapshot (no network, no DB): paging, de-duplication, filtering, ranking, failure handling."""
import asyncio
import httpx
from app.registry import RegistryCache, normalize, score

META = "io.modelcontextprotocol.registry/official"


def srv(name, desc="", status="active", updated="2026-01-01T00:00:00Z", **kw):
    return {"server": {"name": name, "description": desc, "version": "1.0.0", **kw}, "_meta": {META: {"status": status, "updatedAt": updated}}}


NPM = {"packages": [{"registryType": "npm", "identifier": "@x/git-mcp", "transport": {"type": "stdio"}, "environmentVariables": [{"name": "TOKEN"}]}]}
PYPI = {"packages": [{"registryType": "pypi", "identifier": "mcp-git", "transport": {"type": "stdio"}}]}
REMOTE = {"remotes": [{"type": "streamable-http", "url": "https://mcp.example.com/mcp", "headers": [{"name": "Authorization"}]}]}
OCI_ONLY = {"packages": [{"registryType": "oci", "identifier": "docker.io/x/y", "transport": {"type": "stdio"}}]}


def make(pages, fail_after=None):
    calls = []

    def handler(req: httpx.Request):
        calls.append(dict(req.url.params))
        i = len(calls) - 1
        if fail_after is not None and i >= fail_after:
            return httpx.Response(503)
        cur = req.url.params.get("cursor")
        idx = 0 if not cur else int(cur)
        body = {"servers": pages[idx], "metadata": {"count": len(pages[idx])}}
        if idx + 1 < len(pages):
            body["metadata"]["nextCursor"] = str(idx + 1)
        return httpx.Response(200, json=body)
    return RegistryCache(transport=httpx.MockTransport(handler)), calls


def test_paging_dedupe_filter_and_launch():
    pages = [[srv("io.a/git", "Git tools", updated="2026-01-01", **NPM), srv("io.a/old", status="deleted", **NPM), srv("io.a/docker", **OCI_ONLY)],
             [srv("io.a/git", "Git tools v2", updated="2026-03-01", **NPM), srv("io.b/hosted", "Hosted thing", **REMOTE), srv("io.c/py", "Python git", **PYPI)]]
    c, calls = make(pages)
    asyncio.run(c.refresh())
    assert [p.get("cursor") for p in calls] == [None, "1"] and all(p["limit"] == "100" for p in calls)   # pages with limit + cursor, no `search` param
    names = [i["name"] for i in c.items]
    assert sorted(names) == ["io.a/git", "io.b/hosted", "io.c/py"]            # deleted + OCI-only dropped, duplicate collapsed
    git = next(i for i in c.items if i["name"] == "io.a/git")
    assert git["description"] == "Git tools v2"                                # newest version wins
    assert git["launch"] == {"transport": "stdio", "command": "npx", "args": ["-y", "@x/git-mcp"], "url": None, "env": ["TOKEN"]}
    assert next(i for i in c.items if i["name"] == "io.c/py")["launch"]["command"] == "uvx"
    h = next(i for i in c.items if i["name"] == "io.b/hosted")["launch"]
    assert h["transport"] == "http" and h["url"] == "https://mcp.example.com/mcp" and h["env"] == ["Authorization"]
    assert c.state == "ready" and c.error is None


def test_search_ranking_and_minimum_length():
    c, _ = make([[srv("io.x/github", "Repos", **NPM), srv("io.x/other", "Works with github too", **NPM), srv("io.x/gitlab", "Lab", **NPM)]])
    asyncio.run(c.refresh())
    assert [i["name"] for i in c.search("github")] == ["io.x/github", "io.x/other"]   # name match before description match
    assert c.search("g") == [] and c.search("zzz") == []
    assert score(normalize(srv("a/b", "", **NPM))[0], "b") > 0


def test_failure_keeps_stale_snapshot_and_reports_status():
    c, _ = make([[srv("io.x/one", **NPM)]], fail_after=1)
    asyncio.run(c.refresh())
    assert c.state == "ready"
    c._next_try = 0
    asyncio.run(c.refresh())                      # second refresh -> 503
    assert c.state == "ready" and c.error == "HTTP 503" and len(c.items) == 1


def test_first_failure_is_unavailable_with_status_code():
    c, _ = make([[]], fail_after=0)
    asyncio.run(c.refresh())
    assert c.state == "unavailable" and c.error == "HTTP 503" and c.items == []


def test_publisher_icon_and_browse():
    from app.registry import _publisher
    assert _publisher("com.microsoft/playwright") == "microsoft.com"
    assert _publisher("io.github.acme/tool") == "github.com/acme"
    pages = [[srv("com.x/a", "A", icons=[{"src": "https://x.com/i.png"}], **NPM), srv("io.github.b/b", "B", icons=[{"src": "http://insecure/i.png"}], **PYPI)]]
    c, _ = make(pages)
    asyncio.run(c.refresh())
    a = next(i for i in c.items if i["name"] == "com.x/a")
    b = next(i for i in c.items if i["name"] == "io.github.b/b")
    assert a["icon"] == "https://x.com/i.png" and a["publisher"] == "x.com" and a["updated"]
    assert b["icon"] is None                                   # only https icons are kept
    assert len(c.search("")) == 2 and c.search("a") == []      # empty query browses, one char is too short
