import asyncio
from datetime import datetime, timedelta, timezone
from typing import Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import oauth, registry, stt, tts
from ..config import get_settings
from ..core import get_setting, put_setting
from ..db import get_session
from ..integrations import composio
from ..integrations import service as integrations
from ..memory import reembed_all, save_memory, search_memory
from ..models import (
    Conversation,
    Event,
    McpServer,
    Memory,
    Notification,
    Task,
    TaskRun,
    Usage,
)
from ..scheduler import compute_next, run_task
from ..schemas import (
    EventOut,
    HomeOut,
    IntegrationConnectIn,
    IntegrationConnectOut,
    IntegrationFinishIn,
    IntegrationProviderOut,
    IntegrationResolveOut,
    IntegrationSearchOut,
    McpServerOut,
    MemoryOut,
    NotificationOut,
    OAuthFinishIn,
    OAuthStartIn,
    OAuthStartOut,
    Ok,
    PendingApproval,
    Reembedded,
    RegistryConfig,
    RegistryConfigIn,
    RegistryList,
    Started,
    SttStatus,
    SttTicket,
    TaskOut,
    TaskRunOut,
    TtsIn,
    TtsStatus,
    TtsVoices,
    UsageSummary,
)
from ..security import encrypt_json, mint_ticket
from ..tools import mcp_client
from ..workspace import DEFAULT, current, get_scoped, scoped

r = APIRouter()


# ------------------------------------------------------------ memory
class MemIn(BaseModel):
    text: str = Field(max_length=2000)
    kind: str = "semantic"
    project: str | None = None


def mem_out(m: Memory) -> dict:
    return {"id": m.id, "kind": m.kind, "text": m.text, "project": m.project, "source": m.source, "embedded": bool(m.embedding),
            "invalidated": bool(m.invalidated_at), "created_at": m.created_at.isoformat()}


@r.get("/memories", response_model=list[MemoryOut], summary="List or search memories (mode: hybrid|keyword|semantic)")
async def list_memories(q: str | None = None, mode: Literal["hybrid", "keyword", "semantic"] = "hybrid", kind: str | None = None, include_invalid: bool = False, s: AsyncSession = Depends(get_session)):
    if q:
        hits = await search_memory(s, q, mode, 30, kind)
        ids = [h["id"] for h in hits]
        by_id = {m.id: m for m in (await s.execute(select(Memory).where(scoped(Memory), Memory.id.in_(ids)))).scalars()} if ids else {}
        return [mem_out(by_id[h["id"]]) | {"score": h["score"]} for h in hits if h["id"] in by_id]
    stmt = select(Memory).where(scoped(Memory)).order_by(Memory.updated_at.desc()).limit(300)
    if not include_invalid:
        stmt = stmt.where(Memory.invalidated_at.is_(None))
    if kind:
        stmt = stmt.where(Memory.kind == kind)
    return [mem_out(m) for m in (await s.execute(stmt)).scalars()]


@r.post("/memories", response_model=MemoryOut)
async def create_memory(b: MemIn, s: AsyncSession = Depends(get_session)):
    m, _ = await save_memory(s, b.text, b.kind, b.project, "user")
    return mem_out(m)


@r.put("/memories/{mid}", response_model=MemoryOut)
async def edit_memory(mid: str, b: MemIn, s: AsyncSession = Depends(get_session)):
    m = await get_scoped(s, Memory, mid)
    if not m:
        raise HTTPException(404)
    m.text, m.kind, m.project, m.embedding, m.embedding_model, m.invalidated_at = b.text, b.kind, b.project, None, None, None
    await s.commit()
    return mem_out(m)


@r.delete("/memories/{mid}", response_model=Ok)
async def delete_memory(mid: str, s: AsyncSession = Depends(get_session)):
    m = await get_scoped(s, Memory, mid)
    if m:
        await s.delete(m)
        await s.commit()
    return {"ok": True}


@r.post("/memories/reembed", response_model=Reembedded)
async def reembed(s: AsyncSession = Depends(get_session)):
    return {"embedded": await reembed_all(s)}


# ------------------------------------------------------------ tasks
class TaskIn(BaseModel):
    title: str = Field(max_length=120)
    prompt: str = Field(max_length=20_000)
    trigger_type: Literal["manual", "once", "cron", "interval", "event", "condition"] = "manual"
    cron: str | None = None
    interval_seconds: int | None = None
    run_at: datetime | None = None
    timezone: str = "UTC"
    deliver: Literal["inbox", "main"] = "inbox"
    max_iterations: int = Field(15, ge=1, le=50)
    token_budget: int = Field(400_000, ge=1000, le=2_000_000)  # new (uncached) prompt tokens + output; cached re-sent prompt is free
    model_config_id: str | None = None
    enabled: bool = True


def task_out(t: Task) -> dict:
    d = {c.name: getattr(t, c.name) for c in Task.__table__.columns if c.name != "hook_token"}
    for k in ("run_at", "next_run_at", "last_run_at", "created_at"):
        d[k] = d[k].isoformat() if d[k] else None
    if t.trigger_type == "event":
        d["webhook_path"] = f"/hooks/{t.id}?token={t.hook_token}"
    return d


def _apply(t: Task, b: TaskIn) -> None:
    for k, v in b.model_dump().items():
        setattr(t, k, v)
    if t.run_at and t.run_at.tzinfo is None:
        t.run_at = t.run_at.replace(tzinfo=timezone.utc)
    try:
        t.next_run_at = compute_next(t) if t.enabled else None
    except ValueError as e:
        raise HTTPException(422, str(e))


@r.get("/tasks", response_model=list[TaskOut])
async def list_tasks(s: AsyncSession = Depends(get_session)):
    return [task_out(t) for t in (await s.execute(select(Task).where(scoped(Task)).order_by(Task.created_at.desc()))).scalars()]


@r.post("/tasks", response_model=TaskOut)
async def create_task(b: TaskIn, s: AsyncSession = Depends(get_session)):
    t = Task(title=b.title, prompt=b.prompt)
    _apply(t, b)
    s.add(t)
    await s.commit()
    return task_out(t)


@r.put("/tasks/{tid}", response_model=TaskOut)
async def update_task(tid: str, b: TaskIn, s: AsyncSession = Depends(get_session)):
    t = await get_scoped(s, Task, tid)
    if not t:
        raise HTTPException(404)
    _apply(t, b)
    if t.enabled and t.status in ("paused", "failed"):
        t.status, t.failures = "pending", 0
    if not t.enabled:
        t.status = "paused"
    await s.commit()
    return task_out(t)


@r.delete("/tasks/{tid}", response_model=Ok)
async def delete_task(tid: str, s: AsyncSession = Depends(get_session)):
    t = await get_scoped(s, Task, tid)
    if t:
        await s.delete(t)
        await s.commit()
    return {"ok": True}


@r.post("/tasks/{tid}/run", response_model=Started, summary="Run now")
async def run_now(tid: str, s: AsyncSession = Depends(get_session)):
    import asyncio
    t = await get_scoped(s, Task, tid)
    if not t:
        raise HTTPException(404)
    if t.status == "running":
        raise HTTPException(409, "already running")
    asyncio.create_task(run_task(tid, "manual"))
    return {"started": True}


@r.get("/tasks/{tid}/runs", response_model=list[TaskRunOut])
async def task_runs(tid: str, s: AsyncSession = Depends(get_session)):
    if not await get_scoped(s, Task, tid):
        raise HTTPException(404)
    rows = (await s.execute(select(TaskRun).where(TaskRun.task_id == tid).order_by(TaskRun.started_at.desc()).limit(30))).scalars().all()
    return [{"id": x.id, "status": x.status, "output": x.output[:3000], "error": x.error, "conversation_id": x.conversation_id, "usage": x.usage,
             "started_at": x.started_at.isoformat(), "finished_at": x.finished_at.isoformat() if x.finished_at else None} for x in rows]


@r.post("/tasks/{tid}/cancel", response_model=TaskOut, summary="Disable the task")
async def pause_task(tid: str, s: AsyncSession = Depends(get_session)):
    t = await get_scoped(s, Task, tid)
    if not t:
        raise HTTPException(404)
    t.enabled, t.status = False, "cancelled"
    await s.commit()
    return task_out(t)


# ------------------------------------------------------------ activity / usage / notifications
@r.get("/events", response_model=list[EventOut], summary="Activity trace")
async def events(scope_id: str | None = None, limit: int = 200, days: int | None = Query(None, ge=1, le=365, description="Only events from the last N days"), s: AsyncSession = Depends(get_session)):
    stmt = select(Event).order_by(Event.id.desc()).limit(min(limit, 500))
    if days:
        stmt = stmt.where(Event.ts >= datetime.now(timezone.utc) - timedelta(days=days))
    if scope_id:
        stmt = stmt.where(Event.scope_id == scope_id)
    return [{"id": e.id, "ts": e.ts.isoformat(), "scope_type": e.scope_type, "scope_id": e.scope_id, "type": e.type, "payload": e.payload} for e in (await s.execute(stmt)).scalars()]


@r.get("/usage/summary", response_model=UsageSummary)
async def usage_summary(days: int = Query(7, ge=1, le=365), s: AsyncSession = Depends(get_session)):
    since = datetime.now(timezone.utc) - timedelta(days=days)
    by_model = (await s.execute(select(Usage.provider, Usage.model, Usage.purpose, func.count(), func.sum(Usage.input_tokens), func.sum(Usage.output_tokens),
                                       func.sum(Usage.cached_tokens), func.sum(Usage.cost), func.avg(Usage.duration_ms)).where(Usage.ts >= since)
                                .group_by(Usage.provider, Usage.model, Usage.purpose).order_by(func.sum(Usage.cost).desc()))).all()
    day = func.date_trunc("day", Usage.ts)
    by_day = (await s.execute(select(day, func.sum(Usage.input_tokens + Usage.output_tokens), func.sum(Usage.cost)).where(Usage.ts >= since).group_by(day).order_by(day))).all()
    recent = (await s.execute(select(Usage).order_by(Usage.id.desc()).limit(25))).scalars().all()
    return {"by_model": [{"provider": a, "model": b, "purpose": c, "calls": d, "input": int(e or 0), "output": int(f or 0), "cached": int(g or 0), "cost": float(h or 0), "avg_ms": int(i or 0)} for a, b, c, d, e, f, g, h, i in by_model],
            "by_day": [{"day": d.date().isoformat(), "tokens": int(t or 0), "cost": float(c or 0)} for d, t, c in by_day],
            "recent": [{"ts": u.ts.isoformat(), "model": u.model, "purpose": u.purpose, "input": u.input_tokens, "output": u.output_tokens, "cached": u.cached_tokens, "cost": u.cost, "duration_ms": u.duration_ms} for u in recent]}


@r.get("/notifications", response_model=list[NotificationOut])
async def notifications(s: AsyncSession = Depends(get_session)):
    rows = (await s.execute(select(Notification).where(scoped(Notification)).order_by(Notification.ts.desc()).limit(50))).scalars().all()
    return [{"id": n.id, "ts": n.ts.isoformat(), "title": n.title, "body": n.body, "link": n.link, "read": n.read} for n in rows]


@r.post("/notifications/read", response_model=Ok, summary="Mark all as read")
async def read_all(s: AsyncSession = Depends(get_session)):
    for n in (await s.execute(select(Notification).where(scoped(Notification), Notification.read.is_(False)))).scalars():
        n.read = True
    await s.commit()
    return {"ok": True}


# ------------------------------------------------------------ MCP
class McpIn(BaseModel):
    slug: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,30}$")
    name: str = Field(max_length=80)
    description: str = ""
    transport: Literal["stdio", "http"]
    command: str | None = None
    args: list[str] = []
    url: str | None = None
    env: dict[str, str] = {}
    catalog_id: str | None = None


def mcp_out(m: McpServer, sign: dict | None = None) -> dict:
    from ..security import decrypt_json
    provider = getattr(m, "provider", None) or "mcp"
    ref = getattr(m, "provider_ref", None) if isinstance(getattr(m, "provider_ref", None), dict) else {}
    tools_count = int(ref.get("tools_count") or len(m.tools_cache or []) or 0)
    catalog_id = m.catalog_id
    if provider == "composio":
        signin, signin_client = ("signed_in" if m.status == "connected" else "needed"), None
        # Composio rows keep their toolkit in provider_ref; catalog_id is reserved for JSON registry entries so a
        # Composio Figma can never be mistaken for (or hide) the JSON registry's Figma.
        provider_ref = str(ref.get("toolkit") or "") or None
        icon, category = ref.get("icon") or None, ref.get("category") or None
        catalog_id = None
    else:
        signin = "none" if not sign else "signed_in" if sign["signed_in"] else "needed"
        signin_client = (sign or {}).get("client")
        provider_ref = m.catalog_id
        entry = registry.cache.by_id.get(m.catalog_id) if m.catalog_id else None
        icon = (entry or {}).get("icon")
        category = (entry or {}).get("category")
    return {"id": m.id, "slug": m.slug, "name": m.name, "description": m.description, "transport": m.transport, "command": m.command, "args": m.args, "url": m.url,
            "env_keys": list(decrypt_json(m.env_enc).keys()), "enabled": m.enabled, "status": m.status, "last_error": m.last_error,
            "tools": [{"name": t["name"], "description": t["description"], "readonly": t.get("readonly", False)} for t in m.tools_cache], "tool_policy": m.tool_policy, "catalog_id": catalog_id,
            "provider": provider, "integration_key": getattr(m, "integration_key", None), "tools_count": tools_count,
            "signin": signin, "signin_client": signin_client, "provider_ref": provider_ref, "icon": icon, "category": category}


async def mcp_outs(ms: list[McpServer]) -> list[dict]:
    st = await oauth.status([m.id for m in ms])
    return [mcp_out(m, st.get(m.id)) for m in ms]


async def mcp_out1(m: McpServer) -> dict:
    return (await mcp_outs([m]))[0]


@r.get("/mcp/registry", response_model=RegistryList)
async def mcp_registry(q: str = Query("", max_length=60), category: str | None = Query(None, max_length=30), limit: int = Query(60, ge=1, le=200),
                       ids: str | None = Query(None, max_length=400, description="Comma-separated entry ids: exactly these, in this order (chat cards)"),
                       s: AsyncSession = Depends(get_session)):
    """Browse or search the connector registry (docs/registry.md). UNTRUSTED text: nothing here is connected without a click."""
    c = registry.cache
    c.kick()
    installed = {m.catalog_id: m.status for m in (await s.execute(select(McpServer))).scalars()
                 if m.catalog_id and (getattr(m, "provider", None) or "mcp") != "composio"}
    mark = lambda e: {**e, "installed": installed.get(e["id"])}  # noqa: E731
    if ids:
        items = [c.by_id[i] for i in ids.split(",")[:10] if i in c.by_id]
        total = len(items)
    else:
        items, total = c.search(q, category, limit)
    counts: dict[str, int] = {}
    for e in c.items:
        counts[e["category"]] = counts.get(e["category"], 0) + 1
    browsing = len(q.strip()) < 2 and not category and not ids
    return {"state": c.state, "detail": c.error, "total": total,
            "categories": [{"id": k, "label": v, "count": counts[k]} for k, v in c.categories.items() if counts.get(k)],
            "popular": [mark(c.by_id[i]) for i in c.popular] if browsing else [], "items": [mark(e) for e in items]}


def registry_config() -> dict:
    c = registry.cache
    return {"sources": c.source_configs(), "env_url": c.env_url, "state": c.state, "detail": c.error, "entries": len(c.items),
            "updated_at": datetime.fromtimestamp(c.updated_at, timezone.utc).isoformat() if c.updated_at else None}


@r.get("/config/registry", response_model=RegistryConfig)
async def get_registry_config():
    return registry_config()


@r.put("/config/registry", response_model=RegistryConfig)
async def put_registry_config(b: RegistryConfigIn, s: AsyncSession = Depends(get_session)):
    """Save the list of JSON registry URLs (empty/null falls back to REGISTRY_URL). New URLs are downloaded and validated first."""
    c = registry.cache
    urls: list[str] = []
    for raw in (b.urls or []):
        u = (raw or "").strip()
        if not u:
            continue
        if not u.startswith("https://"):
            raise HTTPException(422, "The registry URL must start with https://")
        if u not in urls:
            urls.append(u)
    existing = {src.url for src in c.sources if src.url}
    for u in urls:
        if u in existing:
            continue
        tmp = registry.Registry(file=registry.cache_file_for(u))
        if not await tmp.refresh(u):
            raise HTTPException(422, f"Couldn't use that file ({u}): {tmp.error}")
    c.configure(urls or None)
    await put_setting(s, "registry", {"urls": urls})
    if urls:
        c.kick()
    else:
        c.kick(force=True)   # back to REGISTRY_URL
    return registry_config()


@r.get("/mcp/servers", response_model=list[McpServerOut])
async def mcp_servers(s: AsyncSession = Depends(get_session)):
    return await mcp_outs(list((await s.execute(select(McpServer).order_by(McpServer.created_at))).scalars()))


@r.post("/mcp/servers", response_model=McpServerOut)
async def mcp_create(b: McpIn, s: AsyncSession = Depends(get_session)):
    if b.transport == "stdio" and not b.command:
        raise HTTPException(422, "command required")
    if b.transport == "http" and not (b.url or "").startswith(("https://", "http://")):
        raise HTTPException(422, "valid url required")
    if (await s.execute(select(McpServer).where(McpServer.slug == b.slug))).scalar_one_or_none():
        raise HTTPException(409, "slug already exists")
    m = McpServer(slug=b.slug, name=b.name, description=b.description, transport=b.transport, command=b.command, args=b.args, url=b.url,
                  env_enc=encrypt_json(b.env), catalog_id=b.catalog_id)
    s.add(m)
    await s.commit()
    return await mcp_out1(m)


class McpPatch(BaseModel):
    enabled: bool | None = None
    tool_policy: dict[str, Literal["allow", "ask", "deny"]] | None = None
    env: dict[str, str] | None = None
    args: list[str] | None = None


@r.patch("/mcp/servers/{mid}", response_model=McpServerOut)
async def mcp_patch(mid: str, b: McpPatch, s: AsyncSession = Depends(get_session)):
    m = await s.get(McpServer, mid)
    if not m:
        raise HTTPException(404)
    d = b.model_dump(exclude_unset=True)
    if "enabled" in d:
        m.enabled = d["enabled"]
    if "tool_policy" in d:
        m.tool_policy = d["tool_policy"]
    if d.get("env"):
        m.env_enc = encrypt_json(d["env"])
    if "args" in d:
        m.args = d["args"]
    await s.commit()
    return await mcp_out1(m)


@r.post("/mcp/servers/{mid}/connect", response_model=McpServerOut)
async def mcp_connect(mid: str, s: AsyncSession = Depends(get_session)):
    m = await s.get(McpServer, mid)
    if not m:
        raise HTTPException(404)
    if (getattr(m, "provider", None) or "mcp") == "composio":
        try:
            st = await composio.refresh_status(integrations.snapshot(m))
            if st.get("active"):
                m.status, m.enabled, m.last_error = "connected", True, None
                if st.get("account_id"):
                    m.provider_ref = {**(m.provider_ref or {}), "connected_account_id": st["account_id"]}
            else:
                m.status, m.enabled, m.last_error = "configured", False, "Sign-in required"
        except Exception as e:
            m.status, m.enabled, m.last_error = "error", False, f"Composio: {type(e).__name__}: {str(e)[:200]}"
        await s.commit()
        return await mcp_out1(m)
    snap = {"id": m.id, "transport": m.transport, "command": m.command, "args": m.args, "url": m.url, "env_enc": m.env_enc}
    try:
        tools = await mcp_client.list_tools(snap)
        m.tools_cache, m.status, m.enabled, m.last_error = tools, "connected", True, None
    except BaseException as e:  # includes ExceptionGroup from anyio task groups
        m.status, m.enabled, m.last_error = "error", False, mcp_client.root_cause(e)
    await s.commit()
    return await mcp_out1(m)


@r.post("/mcp/servers/{mid}/disconnect", response_model=McpServerOut)
async def mcp_disconnect(mid: str, s: AsyncSession = Depends(get_session)):
    m = await s.get(McpServer, mid)
    if not m:
        raise HTTPException(404)
    m.status, m.enabled = "disconnected", False
    await s.commit()
    return await mcp_out1(m)


@r.delete("/mcp/servers/{mid}", response_model=Ok)
async def mcp_delete(mid: str, s: AsyncSession = Depends(get_session)):
    m = await s.get(McpServer, mid)
    if m:
        if (getattr(m, "provider", None) or "mcp") == "composio":
            await composio.delete_connected_account(integrations.snapshot(m))
        await s.delete(m)
        await s.commit()
    await oauth.forget(mid)
    return {"ok": True}


# ------------------------------------------------------------ provider-agnostic integrations
def _connection_status_map(rows: list[McpServer]) -> dict[tuple[str, str], str]:
    out: dict[tuple[str, str], str] = {}
    for m in rows:
        provider = getattr(m, "provider", None) or "mcp"
        ref = getattr(m, "provider_ref", None) if isinstance(getattr(m, "provider_ref", None), dict) else {}
        if provider == "composio":
            key = str(ref.get("toolkit") or "")
        else:
            key = m.catalog_id or ""
        if key:
            out[(provider, key)] = m.status
    return out


def _decorate_items(items: list[dict], rows: list[McpServer]) -> list[dict]:
    status = _connection_status_map(rows)
    out = []
    for it in items:
        opts = []
        installed = None
        for o in it.get("providers") or []:
            st = status.get((o.get("connection_provider", ""), o.get("provider_ref", "")))
            opts.append({**o, "installed": st})
            if st and not installed:
                installed = st
        out.append({**it, "providers": opts, "installed": installed})
    return out


@r.get("/integrations/providers", response_model=list[IntegrationProviderOut], summary="Configured integration catalog providers")
async def integration_providers():
    return [p.public() for p in integrations.provider_statuses()]


@r.get("/integrations/search", response_model=IntegrationSearchOut, summary="Search integrations across configured providers")
async def integration_search(q: str = Query("", max_length=100), provider: str | None = Query(None, max_length=40), category: str | None = Query(None, max_length=30),
                             limit: int = Query(12, ge=1, le=200), s: AsyncSession = Depends(get_session)):
    offers = await integrations.search_integrations(q, limit=limit, provider=provider, category=category)
    cards = integrations.group_offers(offers)
    rows = list((await s.execute(select(McpServer))).scalars())
    return {"items": _decorate_items(cards, rows), "providers": [p.public() for p in integrations.provider_statuses()],
            "categories": await integrations.categories(provider)}


@r.get("/integrations/resolve", response_model=IntegrationResolveOut, summary="Resolve chat-card references into integration descriptors")
async def integration_resolve(refs: str = Query("", max_length=1000, description="Comma-separated provider:ref pairs (provider defaults to json)"),
                              s: AsyncSession = Depends(get_session)):
    parsed: list[tuple[str, str]] = []
    for raw in refs.split(",")[:10]:
        raw = raw.strip()
        if not raw:
            continue
        if ":" in raw:
            prov, _, ref = raw.partition(":")
            parsed.append((prov.strip() or "json", ref.strip()))
        else:
            parsed.append(("json", raw))
    cards = await integrations.resolve_refs(parsed)
    rows = list((await s.execute(select(McpServer))).scalars())
    return {"items": _decorate_items(cards, rows)}


@r.post("/integrations/connect", response_model=IntegrationConnectOut, summary="Start a connection for a provider-backed integration")
async def integration_connect(b: IntegrationConnectIn, s: AsyncSession = Depends(get_session)):
    offer = await integrations.get_offer(b.provider, b.provider_ref)
    if not offer:
        raise HTTPException(404, "integration not found in this provider")
    if offer.connection_provider != "composio":
        raise HTTPException(422, "Use the connector flow (/api/mcp/servers) for MCP integrations.")
    redirect_uri = (b.redirect_uri or "").strip() or (get_settings().origins[0].rstrip("/") + "/oauth/callback" if get_settings().origins else None)
    if redirect_uri and not any(redirect_uri == o.rstrip("/") + "/oauth/callback" for o in get_settings().origins):
        raise HTTPException(422, "Sign-in only returns to this app's own addresses.")
    rows = list((await s.execute(select(McpServer).where(McpServer.provider == "composio"))).scalars())
    m = next((r for r in rows if isinstance(r.provider_ref, dict) and r.provider_ref.get("toolkit") == offer.provider_ref), None)
    if not m:
        base = "composio-" + (offer.provider_ref or "app").lower().replace("_", "-")
        base = "".join(c if c.isalnum() or c == "-" else "-" for c in base).strip("-")[:40] or "composio-app"
        taken = {r.slug for r in (await s.execute(select(McpServer))).scalars()}
        slug, i = base, 2
        while slug in taken:
            slug, i = f"{base}-{i}", i + 1
        meta = offer.raw.get("meta") if isinstance(offer.raw.get("meta"), dict) else {}
        m = McpServer(slug=slug, name=(b.name or offer.name)[:80], description=(b.description or offer.description)[:300], transport="composio",
                      provider="composio", integration_key=offer.integration_key,
                      provider_ref={"toolkit": offer.provider_ref, "tools_count": meta.get("tools_count") or 0, "icon": offer.icon,
                                    "category": offer.category, "publisher": offer.publisher}, status="configured", enabled=False)
        s.add(m)
        await s.commit()
        await s.refresh(m)
    try:
        res = await composio.start_connect(offer.provider_ref, m.id, redirect_uri)
        m.last_error = None
        await s.commit()
        return {"status": "pending", "connection": await mcp_out1(m), "redirect_url": res.redirect_url, "pending_id": res.pending_id}
    except Exception as e:
        m.status, m.enabled, m.last_error = "error", False, f"{type(e).__name__}: {str(e)[:300]}"
        await s.commit()
        return {"status": "error", "connection": await mcp_out1(m), "error": m.last_error}


@r.post("/integrations/connect/finish", response_model=IntegrationConnectOut, summary="Finish a hosted connection after the user returns")
async def integration_connect_finish(b: IntegrationFinishIn, s: AsyncSession = Depends(get_session)):
    res = await composio.finish_connect(b.pending_id)
    if res.status == "connected":
        mid = (res.metadata or {}).get("connection_id")
        m = await s.get(McpServer, mid) if mid else None
        if not m:
            return {"status": "error", "error": "The connection record was removed."}
        toolkit = (res.metadata or {}).get("toolkit") or (m.provider_ref or {}).get("toolkit") or ""
        ref = {**(m.provider_ref or {}), "toolkit": toolkit, "connected_account_id": (res.metadata or {}).get("connected_account_id")}
        try:
            offer = await composio.get_toolkit(str(toolkit))
            if offer:
                meta = offer.raw.get("meta") if isinstance(offer.raw.get("meta"), dict) else {}
                ref["tools_count"] = meta.get("tools_count") or ref.get("tools_count") or 0
                ref["icon"] = offer.icon or ref.get("icon")
                ref["category"] = offer.category or ref.get("category")
                m.name, m.description = offer.name[:80], offer.description[:300]
        except Exception:
            pass
        m.provider_ref, m.status, m.enabled, m.last_error = ref, "connected", True, None
        await s.commit()
        return {"status": "connected", "connection": await mcp_out1(m)}
    if res.status == "pending":
        mid = (res.metadata or {}).get("connection_id")
        m = await s.get(McpServer, mid) if mid else None
        return {"status": "pending", "connection": await mcp_out1(m) if m else None}
    return {"status": "error", "error": res.error or "Could not finish the connection."}


# ------------------------------------------------------------ sign-in (OAuth) for remote MCP servers
def _oauth_http(e: oauth.OAuthError) -> HTTPException:
    return HTTPException(409 if e.code == "client_required" else 400, {"code": e.code, "message": str(e)})


@r.post("/mcp/servers/{mid}/oauth/start", response_model=OAuthStartOut, responses={409: {"description": "client_required: this service needs your own OAuth client"}})
async def mcp_oauth_start(mid: str, b: OAuthStartIn, s: AsyncSession = Depends(get_session)):
    """Prepare a sign-in for a remote server and return the URL to open. The redirect must point back at one of this app's own origins."""
    m = await s.get(McpServer, mid)
    if not m or m.transport != "http" or not m.url:
        raise HTTPException(404)
    ru = b.redirect_uri.strip()
    if not any(ru == o.rstrip("/") + "/oauth/callback" for o in get_settings().origins):
        raise HTTPException(422, {"code": "origin", "message": f"Sign-in only returns to this app's own addresses. Add {ru.rsplit('/oauth/callback', 1)[0]} to FRONTEND_ORIGINS."})
    try:
        return {"url": await oauth.start(m.id, m.url, ru, b.client_id, b.client_secret, b.scope)}
    except oauth.OAuthError as e:
        raise _oauth_http(e)
    except httpx.HTTPError as e:
        raise HTTPException(400, {"code": "unreachable", "message": f"Couldn't reach the service ({type(e).__name__})."})


@r.post("/oauth/finish", response_model=McpServerOut)
async def mcp_oauth_finish(b: OAuthFinishIn, s: AsyncSession = Depends(get_session)):
    """The browser came back from the service: store the tokens and connect."""
    if b.error or not b.code:
        oauth._pending.pop(b.state, None)
        raise HTTPException(400, {"code": "denied", "message": "Sign-in was cancelled." if b.error == "access_denied" else f"The service said: {b.error or 'no code'}"})
    try:
        sid = await oauth.finish(b.state, b.code)
    except oauth.OAuthError as e:
        raise _oauth_http(e)
    except httpx.HTTPError as e:
        raise HTTPException(400, {"code": "unreachable", "message": f"Couldn't reach the service ({type(e).__name__})."})
    return await mcp_connect(sid, s)


# ------------------------------------------------------------ voice ticket
@r.get("/stt/status", response_model=SttStatus, summary="Which server-side speech engines can be used right now")
async def stt_status(s: AsyncSession = Depends(get_session)):
    return await stt.status(s)


# ------------------------------------------------------------ voice out (calls)
@r.get("/tts/status", response_model=TtsStatus, summary="Which server-side voices can be used right now")
async def tts_status(s: AsyncSession = Depends(get_session)):
    return await tts.status(s)


@r.post("/tts/kokoro/download", response_model=Ok, summary="Start the one-time download of the local voice model (~350 MB)")
async def tts_kokoro_download():
    asyncio.create_task(tts.download_kokoro())
    return {"ok": True}


@r.get("/tts/voices", response_model=TtsVoices, summary="Voices for one engine")
async def tts_voices(provider: Literal["kokoro", "openai", "elevenlabs", "deepgram"], s: AsyncSession = Depends(get_session)):
    if provider == "kokoro":
        return {"voices": tts.kokoro_voices()}
    if provider == "elevenlabs":
        return {"voices": await tts.elevenlabs_voices(await get_setting(s, "tts"))}
    return {"voices": tts.VOICES[provider]}


@r.post("/tts", response_class=Response, summary="Speak one sentence (audio bytes)",
        responses={200: {"content": {"audio/mpeg": {"schema": {"type": "string", "format": "binary"}}, "audio/wav": {"schema": {"type": "string", "format": "binary"}}}}})
async def tts_speak(b: TtsIn, s: AsyncSession = Depends(get_session)):
    try:
        audio, mime = await tts.speak(s, b.provider, b.text, b.voice, b.lang)
    except tts.TtsError as e:
        raise HTTPException(409, str(e))
    return Response(audio, media_type=mime)


@r.post("/stt/ticket", response_model=SttTicket)
async def stt_ticket():
    return {"ticket": mint_ticket(60)}


# ------------------------------------------------------------ home (the agent's "today" view) + approvals inbox + brief
@r.get("/approvals", response_model=list[PendingApproval], summary="Approval requests waiting for the user (interactive and unattended)")
async def approvals(s: AsyncSession = Depends(get_session)):
    from ..agent import PENDING
    out = []
    for p in sorted(PENDING.values(), key=lambda x: x["ts"]):
        if p.get("workspace_id", DEFAULT) != current():
            continue
        c = await s.get(Conversation, p["conversation_id"])
        out.append({**p, "title": c.title if c else "", "where": "/chat" if c and c.kind == "main" else f"/c/{p['conversation_id']}"})
    return out


@r.get("/home", response_model=HomeOut, summary="Everything the Home screen needs")
async def home(s: AsyncSession = Depends(get_session)):
    from ..agent import MANAGER, PENDING
    from ..core import agent_paused, main_conversation_id, unreadable_provider_keys
    running = [{"run_id": x.id, "conversation_id": x.conversation_id, "headless": x.headless} for x in MANAGER.runs.values() if not x.done]
    titles: dict[str, str] = {}
    if running:
        ids = {x["conversation_id"] for x in running}
        titles = dict((await s.execute(select(Conversation.id, Conversation.title).where(scoped(Conversation), Conversation.id.in_(ids)))).all())
    running = [{**x, "title": titles[x["conversation_id"]]} for x in running if x["conversation_id"] in titles]
    upcoming = (await s.execute(select(Task).where(scoped(Task), Task.enabled.is_(True), Task.next_run_at.is_not(None)).order_by(Task.next_run_at).limit(5))).scalars().all()
    brief_row = (await s.execute(
        select(Task, TaskRun).outerjoin(TaskRun, and_(TaskRun.task_id == Task.id, TaskRun.status == "completed"))
        .where(scoped(Task), Task.title == "Morning brief").order_by(TaskRun.started_at.desc().nulls_last()).limit(1)
    )).first()
    brief_task, brief_run = brief_row if brief_row else (None, None)
    latest = {"text": brief_run.output, "at": brief_run.started_at.isoformat()} if brief_run and brief_run.output else None
    notif_rows = (await s.execute(
        select(Notification, func.count().filter(Notification.read.is_(False)).over().label("unread"))
        .where(scoped(Notification)).order_by(Notification.ts.desc()).limit(5)
    )).all()
    unread = int(notif_rows[0][1]) if notif_rows else 0
    updates = [n for n, _ in notif_rows]
    bad = await unreadable_provider_keys(s)
    return {"keys_unreadable": bad, "paused": await agent_paused(s), "main_id": await main_conversation_id(s), "running": running, "pending_approvals": sum(1 for p in PENDING.values() if p.get("workspace_id", DEFAULT) == current()), "unread": unread,
            "upcoming": [{"id": t.id, "title": t.title, "next_run_at": t.next_run_at.isoformat(), "trigger_type": t.trigger_type} for t in upcoming],
            "brief": {"enabled": bool(brief_task and brief_task.enabled), "id": brief_task.id if brief_task else None, "latest": latest},
            "updates": [{"id": n.id, "ts": n.ts.isoformat(), "title": n.title, "body": n.body[:240], "link": n.link, "read": n.read} for n in updates]}


class BriefIn(BaseModel):
    enabled: bool = True
    timezone: str = "UTC"
    hour: int = Field(8, ge=0, le=23)
    minute: int = Field(30, ge=0, le=59)


BRIEF_PROMPT = """Prepare the user's morning brief. Use what you know from memory and, if any connected apps are available (mcp_load_tools), what is on their calendar, inbox and chats today.
Write it for a busy person: 1) the 3 things that matter most today, 2) quick decisions waiting on them, 3) prep for meetings if any, 4) anything urgent or overdue. Prepare drafts for follow-ups instead of sending anything.
If you have no connected apps or memories yet, say in two lines what you would need to make the brief useful (e.g. connect calendar/email). Keep it under 200 words."""


@r.post("/brief", response_model=TaskOut, summary="Create/update/disable the daily morning brief")
async def brief(b: BriefIn, s: AsyncSession = Depends(get_session)):
    t = (await s.execute(select(Task).where(scoped(Task), Task.title == "Morning brief").limit(1))).scalar_one_or_none()
    if not t:
        t = Task(title="Morning brief", prompt=BRIEF_PROMPT)
        s.add(t)
    t.trigger_type, t.cron, t.timezone, t.deliver, t.enabled = "cron", f"{b.minute} {b.hour} * * *", b.timezone, "main", b.enabled
    t.status = "pending" if b.enabled else "paused"
    try:
        t.next_run_at = compute_next(t) if b.enabled else None
    except ValueError as e:
        raise HTTPException(422, str(e))
    await s.commit()
    return task_out(t)
