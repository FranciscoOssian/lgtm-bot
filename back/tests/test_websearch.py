"""web_search / web_fetch: HTML cleaning (reweb ideas), URL normalization, SSRF guard, search parsing and fallbacks (no network)."""
import asyncio
from types import SimpleNamespace

import pytest

from app import agent, websearch
from app.tools import builtin
from app.tools.base import ToolContext, ToolError


def test_html_to_text_strips_noise_keeps_structure_and_links():
    page = """<!doctype html><html lang="pt-BR"><head><title>Vaga React - Acme</title>
    <meta name="description" content="Vaga remota"><meta property="article:published_time" content="2026-12-18">
    <script>var evil = 1;</script><style>.x{}</style></head>
    <body><header>menu topo</header><nav><a href="/x">Home</a></nav>
    <main><h1>Vaga React</h1><p>Empresa <b>Acme</b> procura React + C#/.NET <a href="https://acme.com/jobs/1?utm_source=x&b=2&a=1">candidatar</a>.</p>
    <ul><li>Remoto</li><li>Pleno</li></ul>
    <p><math><annotation encoding="application/x-tex">x^2</annotation></math></p>
    <code>npm run dev</code><img src="/logo.png" alt="Logo Acme"><footer>rodape</footer></main></body></html>"""
    text, meta = websearch.html_to_text(page, "https://acme.com/jobs/1")
    assert "# Vaga React" in text
    assert "menu topo" not in text and "rodape" not in text and "var evil" not in text and "Home" not in text
    assert "candidatar" in text and "utm_source" not in text and "https://acme.com/jobs/1?a=1&b=2" in text
    assert "- Remoto" in text and "- Pleno" in text
    assert "`x^2`" in text and "[image: Logo Acme]" in text
    assert meta["title"] == "Vaga React - Acme" and meta["summary"] == "Vaga remota" and meta["published"] == "2026-12-18"
    assert meta["language"] == "pt-BR"


def test_void_noise_tags_do_not_swallow_the_page():
    page = '<html><head><meta charset="utf-8"><link rel="stylesheet" href="/a.css"></head><body><p>conteudo real</p></body></html>'
    text, meta = websearch.html_to_text(page, "https://example.com/")
    assert "conteudo real" in text


def test_normalize_url_and_links():
    assert websearch.normalize_url("HTTPS://Acme.com/jobs/1/?utm_source=x&b=2&a=1#:~:text=hi") == "https://acme.com/jobs/1?a=1&b=2"
    assert websearch._clean_href("#anchor", "https://x.com/") == ""
    assert websearch._clean_href("/jobs/1?utm_source=x&b=2&a=1", "https://acme.com/list/") == "https://acme.com/jobs/1?a=1&b=2"


def test_plain_text_and_json_pass_through():
    text, meta = websearch.page_text('{"a": 1}', "application/json", "https://x.com/")
    assert text == '{"a": 1}' and meta == {}
    text, meta = websearch.page_text("hello   world", "text/plain", "https://x.com/")
    assert text == "hello world"


def test_bing_parser_and_redirect_decode():
    html = """<ol><li class="b_algo"><div><h2><a href="https://www.bing.com/ck/a?!&&p=abc&u=a1aHR0cHM6Ly9leGFtcGxlLmNvbS9qb2JzLzE_dXRtX3NvdXJjZT14&ntb=1">Vaga React</a></h2></div>
    <div class="b_caption"><p class="b_lineclamp2">Remota, pleno<strong>React</strong> &amp; C#.</p></div></li>
    <li class="b_algo"><h2><a href="https://other.example/page">Other</a></h2><div class="b_caption"><p>Short</p></div></li></ol>"""
    p = websearch._BingParser()
    p.feed(html); p.close()
    assert p.results[0]["title"] == "Vaga React"
    assert p.results[0]["url"] == "https://example.com/jobs/1?utm_source=x"
    assert p.results[0]["snippet"] == "Remota, plenoReact & C#."
    assert p.results[1]["url"] == "https://other.example/page"


def test_search_falls_back_when_engines_fail(monkeypatch):
    async def boom(*a, **k):
        raise ValueError("bot check")

    async def wiki(q, limit):
        return [{"title": "Fortaleza", "url": "https://pt.wikipedia.org/wiki/Fortaleza", "snippet": "capital"}]

    websearch._cache.clear()
    monkeypatch.setattr(websearch, "bing_search", boom)
    monkeypatch.setattr(websearch, "ddg_search", boom)
    monkeypatch.setattr(websearch, "wiki_search", wiki)
    results, engine = asyncio.run(websearch.search("Fortaleza", 3))
    assert engine == "wikipedia" and results[0]["title"] == "Fortaleza"


def test_search_uses_bing_first_and_caches(monkeypatch):
    calls = []

    async def bing(q, limit):
        calls.append(q)
        return [{"title": "T", "url": "https://example.com/", "snippet": "S"}]

    async def never(*a, **k):
        raise AssertionError("fallback must not run when bing answers")

    websearch._cache.clear()
    monkeypatch.setattr(websearch, "bing_search", bing)
    monkeypatch.setattr(websearch, "ddg_search", never)
    monkeypatch.setattr(websearch, "wiki_search", never)
    r1, e1 = asyncio.run(websearch.search("Python  asyncio", 3))
    r2, e2 = asyncio.run(websearch.search("python asyncio", 3))
    assert e1 == "bing" and e2 == "cache" and r2 == r1 and calls == ["Python  asyncio"]


def test_format_helpers():
    out = websearch.format_search("q", [{"title": "T", "url": "https://x/", "snippet": "Desc …Leia mais"}], "bing")
    assert "https://x/" in out and "Leia mais" not in out
    page = websearch.FetchedPage(200, "https://x/", "Title", "Desc", {"published": "2026-01-01"}, "Body text", ["https://x/a"])
    out = websearch.format_page(page)
    assert "Title: Title" in out and "Published: 2026-01-01" in out and "Body text" in out and "https://x/a" in out


def test_fetch_blocks_private_addresses(monkeypatch):
    async def fake_check(url):
        raise ValueError("blocked: URL resolves to a private/internal address")

    monkeypatch.setattr(websearch, "check_host", fake_check)
    with pytest.raises(ValueError):
        asyncio.run(websearch.fetch_page("http://127.0.0.1:8000/health"))


def test_tools_registered_and_mapped_to_web_rule(tmp_path):
    tools = {t.name: t for t in builtin.BUILTIN}
    assert agent.category(tools["web_search"]) == "web" and agent.category(tools["web_fetch"]) == "web"
    async def fake_search(q, limit):
        return [{"title": "T", "url": "https://x/", "snippet": "S"}], "bing"
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(websearch, "search", fake_search)
    ctx = ToolContext("c", tmp_path, lambda e: None)
    out = asyncio.run(builtin.web_search({"query": "jobs", "limit": 1}, ctx))
    assert "Results for 'jobs'" in out and "https://x/" in out
    monkeypatch.undo()
    with pytest.raises(ToolError):
        asyncio.run(builtin.web_search({"query": "   "}, ctx))


def test_spill_writes_full_output_to_workspace(tmp_path):
    ctx = ToolContext("c", tmp_path, lambda e: None)
    small, spilled = agent._spill(ctx, "abc", 100)
    assert small == "abc" and not spilled and not (tmp_path / ".out").exists()
    text = "x" * 500
    head, spilled = agent._spill(ctx, text, 100)
    assert spilled and head.startswith("[output truncated: showing 100 of 500 chars; full output saved to .out/")
    rel = head.split("saved to ")[1].split(" ")[0]
    assert head.endswith("\n" + "x" * 100)
    assert (tmp_path / rel).read_text() == text
