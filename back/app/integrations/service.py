"""Provider orchestration for the integration domain.

The agent, tools and routes call this module; it fans out to configured catalog providers and dispatches connection
operations to the right adapter. No provider-specific conditionals belong outside the adapters.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from ..config import get_settings
from ..tools.base import ToolError
from . import composio
from .base import (
    ConnectionProvider,
    IntegrationOffer,
    ProviderStatus,
    ToolDef,
    ToolSummary,
    canonical_key,
    norm_key,
)
from .json_provider import JsonCatalog, McpConnectionProvider

log = logging.getLogger("integrations")

DISCOVERY_TIMEOUT = 5.0
SEARCH_TIMEOUT = 5.0

CATALOGS: dict[str, Any] = {"json": JsonCatalog(), "composio": composio.ComposioCatalog()}


class ComposioConnectionProvider:
    id = "composio"

    async def search_tools(self, conn: dict, query: str, limit: int) -> list[ToolSummary]:
        return await composio.search_tools(conn, query, limit)

    async def load_tools(self, conn: dict, names: list[str]) -> list[ToolDef]:
        return await composio.load_tools(conn, names)

    async def execute(self, conn: dict, tool: str, args: dict, timeout: float, output_limit: int) -> str:
        return await composio.execute(conn, tool, args, timeout, output_limit)


CONNECTIONS: dict[str, ConnectionProvider] = {"mcp": McpConnectionProvider(), "composio": ComposioConnectionProvider()}


def _wanted_ids() -> list[str]:
    raw = getattr(get_settings(), "integration_providers", "json,composio") or "json,composio"
    out = []
    for x in raw.split(","):
        pid = x.strip().lower()
        if pid and pid in CATALOGS and pid not in out:
            out.append(pid)
    return out or ["json"]


def configured_catalog_ids() -> list[str]:
    return [pid for pid in _wanted_ids() if CATALOGS[pid].configured()]


def provider_statuses() -> list[ProviderStatus]:
    out = []
    for pid in _wanted_ids():
        try:
            out.append(CATALOGS[pid].status())
        except Exception as e:  # a provider status must never break the endpoint
            out.append(ProviderStatus(pid, getattr(CATALOGS[pid], "name", pid), False, "unavailable", type(e).__name__))
    return out


def _rank(offer: IntegrationOffer, query: str) -> int:
    q = norm_key(query) if query.strip() else ""
    if not q:
        return 1
    n, k = norm_key(offer.name), offer.integration_key
    s = 0
    if q == k or q == n:
        s += 100
    elif k.startswith(q) or n.startswith(q):
        s += 60
    elif q in k or q in n:
        s += 40
    hay = f"{offer.tagline} {offer.description} {offer.publisher}".lower()
    if q in hay or q.replace("-", " ") in hay:
        s += 10
    if offer.official:
        s += 20
    return max(s, 1) if s else 0


async def search_integrations(query: str, limit: int = 10, provider: str | None = None, category: str | None = None) -> list[IntegrationOffer]:
    """Search every configured catalog provider. Remote providers are called on demand, cached in their adapter and
    time-limited; a failing provider never hides results from the others."""
    ids = [provider] if provider else configured_catalog_ids()
    ids = [pid for pid in ids if pid in CATALOGS and CATALOGS[pid].configured()]

    async def one(pid: str) -> list[IntegrationOffer]:
        try:
            cat = CATALOGS[pid]
            if category:
                res = cat.search(query, limit, category=category)
            else:
                res = cat.search(query, limit)
            return await asyncio.wait_for(res, timeout=DISCOVERY_TIMEOUT)
        except Exception as e:
            log.info("integration catalog %s failed: %s", pid, type(e).__name__)
            return []

    results = await asyncio.gather(*(one(pid) for pid in ids))
    ranked: list[tuple[int, int, int, IntegrationOffer]] = []
    for pi, offers in enumerate(results):
        for oi, o in enumerate(offers):
            ranked.append((-_rank(o, query), pi, oi, o))
    ranked.sort(key=lambda x: (x[0], x[1], x[2]))
    return [o for _s, _p, _i, o in ranked[:limit]]


async def categories(provider: str | None = None) -> list[dict]:
    """Merged category counts from the configured catalog providers (JSON registries + Composio snapshot)."""
    ids = [provider] if provider else configured_catalog_ids()
    merged: dict[str, dict] = {}
    for pid in ids:
        cat = CATALOGS.get(pid)
        if not cat or not cat.configured() or not hasattr(cat, "categories"):
            continue
        try:
            rows = cat.categories()
            if asyncio.iscoroutine(rows):
                rows = await rows
        except Exception:
            rows = []
        for row in rows or []:
            cid = row.get("id", "other")
            if cid in merged:
                merged[cid]["count"] += int(row.get("count", 0))
            else:
                merged[cid] = {"id": cid, "label": row.get("label", cid), "count": int(row.get("count", 0))}
    return list(merged.values())


async def get_offer(provider: str, ref: str) -> IntegrationOffer | None:
    cat = CATALOGS.get(provider)
    if not cat or not cat.configured() or not ref:
        return None
    try:
        return await asyncio.wait_for(cat.get(ref), timeout=DISCOVERY_TIMEOUT)
    except Exception as e:
        log.info("integration catalog %s get(%s) failed: %s", provider, ref, type(e).__name__)
        return None


def _card(group: list[IntegrationOffer]) -> dict:
    first = group[0]
    return {
        "id": first.provider_ref,
        "integration_key": first.integration_key,
        "name": first.name,
        "tagline": first.tagline,
        "description": first.description,
        "icon": first.icon,
        "category": first.category,
        "publisher": first.publisher,
        "official": any(o.official for o in group),
        "signin": any(o.signin for o in group),
        "provider": first.provider,
        "provider_ref": first.provider_ref,
        "connection_provider": first.connection_provider,
        "auth_kind": first.auth_kind,
        "providers": [o.option() for o in group],
    }


def _group(offers: list[IntegrationOffer]) -> list[dict]:
    groups: dict[str, list[IntegrationOffer]] = {}
    for o in offers:
        groups.setdefault(o.integration_key, []).append(o)
    return [_card(g) for g in groups.values()]


async def suggest(need: str, connected_keys: set[str], limit: int = 3) -> list[dict]:
    """Unconnected integrations matching `need`, grouped by canonical integration across providers."""
    offers = await search_integrations(need, limit=max(limit * 4, 12))
    keys = {norm_key(k) for k in connected_keys if k}
    offers = [o for o in offers if o.integration_key not in keys]
    return _group(offers)[:limit]


def group_offers(offers: list[IntegrationOffer]) -> list[dict]:
    return _group(offers)


async def resolve_refs(refs: list[tuple[str, str]]) -> list[dict]:
    """Resolve (provider, provider_ref) pairs from a chat card into grouped descriptors."""
    offers: list[IntegrationOffer] = []
    for provider, ref in refs[:10]:
        o = await get_offer(provider, ref)
        if o:
            offers.append(o)
    return _group(offers)


# ------------------------------------------------------------------ connection snapshots

def snapshot(row: Any) -> dict:
    """McpServer row -> the dict shape ToolContext carries for one connected integration."""
    ref = getattr(row, "provider_ref", None)
    ref = ref if isinstance(ref, dict) else {}
    policy = getattr(row, "tool_policy", None) or {}
    cache = [t for t in (getattr(row, "tools_cache", None) or []) if policy.get(t.get("name")) != "deny"]
    provider = getattr(row, "provider", None) or "mcp"
    return {
        "id": getattr(row, "id", None),
        "slug": getattr(row, "slug", ""),
        "name": getattr(row, "name", ""),
        "description": getattr(row, "description", "") or "",
        "provider": provider,
        "provider_ref": ref,
        "integration_key": getattr(row, "integration_key", None) or canonical_key(getattr(row, "name", None)),
        "transport": getattr(row, "transport", None),
        "command": getattr(row, "command", None),
        "args": getattr(row, "args", None) or [],
        "url": getattr(row, "url", None),
        "env_enc": getattr(row, "env_enc", None),
        "tools_cache": cache,
        "tool_policy": policy,
        "tool_count": ref.get("tools_count") or len(getattr(row, "tools_cache", None) or []),
    }


def connected_integration_keys(servers: dict[str, dict]) -> set[str]:
    return {canonical_key(s.get("integration_key"), s.get("name"), s.get("slug")) for s in servers.values()}


def _adapter(conn: dict) -> ConnectionProvider:
    pid = conn.get("provider") or "mcp"
    return CONNECTIONS.get(pid, CONNECTIONS["mcp"])


def _tool_def_from_cache(conn: dict, name: str) -> dict | None:
    for t in conn.get("tools_cache") or []:
        if t.get("name") == name or t.get("external_name") == name:
            return t
    return None


async def search_remote_tools(ctx: Any, query: str, server: str | None, limit: int) -> list[tuple[str, str, str]]:
    """Remote tool search for connected providers that don't keep a full local tools_cache (Composio)."""
    if limit <= 0:
        return []
    targets = []
    for slug, conn in (getattr(ctx, "mcp_servers", None) or {}).items():
        if server and slug != server:
            continue
        if (conn.get("provider") or "mcp") == "mcp":
            continue
        targets.append((slug, conn))
    if not targets:
        return []

    async def one(slug: str, conn: dict):
        try:
            summaries = await asyncio.wait_for(_adapter(conn).search_tools(conn, query, limit), timeout=SEARCH_TIMEOUT)
            return [(slug, s.name, s.description) for s in summaries]
        except Exception as e:
            log.info("remote tool search failed for %s: %s", slug, type(e).__name__)
            return []

    chunks = await asyncio.gather(*(one(slug, conn) for slug, conn in targets))
    out: list[tuple[str, str, str]] = []
    for chunk in chunks:
        out.extend(chunk)
    return out[:limit]


async def load_connection_tools(conn: dict, names: list[str]) -> list[ToolDef]:
    adapter = _adapter(conn)
    return await adapter.load_tools(conn, names)


async def execute_tool(ctx: Any, slug: str, tool_name: str, args: dict) -> str:
    conn = (getattr(ctx, "mcp_servers", None) or {}).get(slug)
    if not conn:
        raise ToolError(f"unknown server '{slug}'")
    adapter = _adapter(conn)
    return await adapter.execute(conn, tool_name, args, ctx.tool_timeout * 2, ctx.output_limit)


def tool_def_for(ctx: Any, slug: str, tool_name: str) -> dict | None:
    """The activated tool's definition (loaded schema), used to build the dynamic Tool."""
    full = f"mcp__{slug}__{tool_name}"
    defs = getattr(ctx, "tool_defs", None) or {}
    if full in defs:
        return defs[full]
    conn = (getattr(ctx, "mcp_servers", None) or {}).get(slug) or {}
    return _tool_def_from_cache(conn, tool_name)


def remote_tool_count(conn: dict) -> int:
    return int(conn.get("tool_count") or len(conn.get("tools_cache") or []) or 0)


__all__ = [
    "CATALOGS",
    "CONNECTIONS",
    "categories",
    "configured_catalog_ids",
    "connected_integration_keys",
    "execute_tool",
    "get_offer",
    "group_offers",
    "load_connection_tools",
    "provider_statuses",
    "remote_tool_count",
    "resolve_refs",
    "search_integrations",
    "search_remote_tools",
    "snapshot",
    "suggest",
    "tool_def_for",
]
