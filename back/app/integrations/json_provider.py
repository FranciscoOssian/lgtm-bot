"""The existing JSON registry + MCP connection provider, adapted to the provider interfaces.

Behaviour is intentionally identical to the previous code: the registry cache/search/score stay in app/registry.py,
MCP connections still execute through app/tools/mcp_client.py and OAuth stays in app/oauth.py.
"""
from __future__ import annotations

import re

from .. import registry
from ..tools import mcp_client
from ..tools.base import ToolError
from .base import IntegrationOffer, ProviderStatus, ToolDef, ToolSummary, canonical_key


class JsonCatalog:
    id = "json"
    name = "JSON Registry"

    def configured(self) -> bool:
        return True

    def status(self) -> ProviderStatus:
        c = registry.cache
        state = getattr(c, "state", "ready")
        state = state if state in ("ready", "loading", "unavailable", "unset") else "loading"
        return ProviderStatus(self.id, self.name, True, state, getattr(c, "error", None))

    async def search(self, query: str, limit: int = 5, category: str | None = None) -> list[IntegrationOffer]:
        c = registry.cache
        if hasattr(c, "kick"):
            c.kick()
        if hasattr(c, "search"):
            items, _ = c.search(query, category, limit)
            return [_offer(e) for e in items]
        # compatibility with minimal registry doubles used in tests (items + kick only)
        q = (query or "").strip().lower()
        items = list(getattr(c, "items", []))
        if category:
            items = [e for e in items if e.get("category") == category]
        if len(q) >= 2:
            terms = [t for t in re.findall(r"[\w.-]+", q) if len(t) > 2] or [q]
            scored = []
            for e in items:
                hay_tools = " ".join(e.get("tools", [])).lower()
                hay = f"{e.get('name', '')} {e.get('tagline', '')} {e.get('description', '')}".lower()
                sc = sum((10 if t in hay_tools else 0) + (3 if t in hay else 0) for t in terms)
                if sc:
                    scored.append((sc, e))
            scored.sort(key=lambda x: (-x[0], x[1].get("name", "")))
            items = [e for _, e in scored]
        return [_offer(e) for e in items[:limit]]

    async def categories(self) -> list[dict]:
        c = registry.cache
        counts: dict[str, int] = {}
        for e in getattr(c, "items", []):
            cat = e.get("category", "other")
            counts[cat] = counts.get(cat, 0) + 1
        cats = getattr(c, "categories", None) or {}
        order = list(cats.items()) if isinstance(cats, dict) else []
        seen = {k for k, _ in order}
        order += [(k, "Other") for k in counts if k not in seen]
        return [{"id": k, "label": v, "count": counts.get(k, 0)} for k, v in order if counts.get(k, 0)]

    async def get(self, ref: str) -> IntegrationOffer | None:
        c = registry.cache
        if hasattr(c, "kick"):
            c.kick()
        by_id = getattr(c, "by_id", None)
        e = by_id.get(ref) if isinstance(by_id, dict) else None
        if e is None:
            e = next((x for x in getattr(c, "items", []) if x.get("id") == ref), None)
        return _offer(e) if e else None


def _offer(e: dict) -> IntegrationOffer:
    connect = e.get("connect") or {}
    auth = connect.get("auth") or "none"
    return IntegrationOffer(
        integration_key=canonical_key(e.get("integration"), e.get("name"), e.get("id")),
        name=e.get("name", ""),
        provider="json",
        provider_ref=e.get("id", ""),
        connection_provider="mcp",
        tagline=e.get("tagline", ""),
        description=e.get("description", ""),
        icon=e.get("icon"),
        category=e.get("category", "other"),
        publisher=(e.get("publisher") or {}).get("name", ""),
        official=bool(e.get("official")),
        auth_kind=auth,
        signin=auth == "oauth",
        raw=e,
    )


class McpConnectionProvider:
    """Tools and execution for MCP connections (JSON registry entries and custom servers)."""
    id = "mcp"

    async def search_tools(self, conn: dict, query: str, limit: int) -> list[ToolSummary]:
        # MCP tools are cached locally (tools_cache); BM25 search is done by the caller over every connected cache.
        return []

    async def load_tools(self, conn: dict, names: list[str]) -> list[ToolDef]:
        cache = conn.get("tools_cache") or []
        by_name = {t["name"]: t for t in cache}
        by_full = {f"mcp__{conn['slug']}__{t['name']}": t for t in cache}
        if not names:
            return [_def(t) for t in cache]
        unknown = [n for n in names if n not in by_name and n not in by_full]
        if unknown:
            raise ToolError(f"unknown tools in {conn['slug']}: {', '.join(unknown)}. Use mcp_search_tools to find names.")
        out, seen = [], set()
        for n in names:
            t = by_name.get(n) or by_full.get(n)
            if t is not None and t["name"] not in seen:
                seen.add(t["name"])
                out.append(_def(t))
        return out

    async def execute(self, conn: dict, tool: str, args: dict, timeout: float, output_limit: int) -> str:
        return await mcp_client.call_tool(conn, tool, args, timeout, output_limit)


def _def(t: dict) -> ToolDef:
    return ToolDef(name=t["name"], description=t.get("description", ""), schema=t.get("schema") or {"type": "object", "properties": {}},
                   readonly=bool(t.get("readonly")), external_name=t.get("external_name") or t["name"])
