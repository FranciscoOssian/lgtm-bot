"""Composio adapter: translates Composio toolkits/sessions/connected accounts into the internal domain.

Only this module knows the Composio API/SDK. Everything it returns is an IntegrationOffer / ToolSummary / ToolDef /
ConnectResult; no Composio meta tools, sessions, auth configs or workbench concepts leak to the agent or UI.

Configuration: COMPOSIO_API_KEY in the environment (Settings.composio_api_key). The stable Composio user_id and the
reusable session_id live in the `composio` Setting row. Catalog/status calls use the official REST API; sessions,
tool search/execution and Connect Links use the official `composio` Python SDK (AsyncComposio).
"""
from __future__ import annotations

import asyncio
import inspect
import json
import logging
import re
import secrets
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from ..config import get_settings
from ..db import SessionLocal
from ..models import Setting
from ..tools.base import ToolError, truncate
from .base import (
    ConnectResult,
    IntegrationOffer,
    ProviderStatus,
    ToolDef,
    ToolSummary,
    as_tool_def,
    canonical_key,
    norm_key,
)

log = logging.getLogger("integrations.composio")

BASE_URL = "https://backend.composio.dev/api/v3.1"
SNAPSHOT_SCHEMA = "lgtm-bot.composio-registry/v1"
SNAPSHOT_FILE = Path(__file__).resolve().parent.parent.parent / "data" / "composio-registry.json"  # /app/data/composio-registry.json in Docker, back/data/ in dev
# Composio has hundreds of granular tags; the UI uses the same canonical categories as the JSON registry.
CATEGORY_LABELS = {
    "files": "Files & docs", "mail": "Mail", "messages": "Messages", "notes": "Notes", "tasks": "Tasks",
    "dev": "Developer", "data": "Data", "web": "Web", "design": "Design", "docs": "Docs", "research": "Research",
    "sales": "Sales", "finance": "Finance", "commerce": "Commerce", "travel": "Travel", "events": "Events",
    "health": "Health", "legal": "Legal", "education": "Education", "media": "Media", "ai": "AI", "other": "Other",
}
_CATEGORY_RULES: list[tuple[str, list[str]]] = [
    ("mail", ["email", "mail", "newsletter"]),
    ("notes", ["notes", "wiki", "knowledge"]),
    ("design", ["design", "figma", "canva", "graphic", "image-design", "photo"]),
    ("media", ["video", "audio", "music", "media", "transcription", "speech", "podcast", "lifestyle", "entertainment", "news"]),
    ("docs", ["document", "pdf", "signature", "proposal", "contract"]),
    ("finance", ["account", "finance", "payment", "invoice", "billing", "bank", "tax"]),
    ("commerce", ["ecommerce", "commerce", "shopping", "store", "retail", "catalog"]),
    ("sales", ["crm", "sales", "marketing", "customer-support", "support", "lead", "ads", "social-media", "contact"]),
    ("data", ["analytics", "business-intelligence", "dashboard", "data", "database", "spreadsheet", "market-data"]),
    ("web", ["web-scraping", "web-search", "browser", "search", "seo", "url-shortener", "website"]),
    ("dev", ["developer", "code", "devops", "github", "gitlab", "testing", "security-identity", "it-operations", "server-monitoring", "infrastructure", "cloud", "app-builder", "internet-of-things", "mcp"]),
    ("messages", ["communication", "team-chat", "chat", "phone-sms", "sms", "messaging", "slack", "teams", "video-conferencing", "team-collaboration", "notification"]),
    ("tasks", ["project-management", "task-management", "productivity", "time-tracking", "ticketing", "kanban", "forms-surveys", "human-resources", "hr-", "recruitment", "product-management"]),
    ("events", ["scheduling", "calendar", "event"]),
    ("travel", ["travel", "flight", "hotel"]),
    ("health", ["health", "medical", "fitness", "wellness"]),
    ("legal", ["legal", "law"]),
    ("education", ["education", "learning", "course", "school"]),
    ("ai", ["artificial-intelligence", "ai-", "ai", "llm", "machine-learning", "chatbot"]),
    ("files", ["file", "storage", "drive"]),
]


def _canonical_category(raw: Any) -> str | None:
    if isinstance(raw, dict):
        raw = raw.get("slug") or raw.get("id") or raw.get("name") or ""
    r = norm_key(str(raw or ""))
    if not r or r in ("model-context-protocol", "popular"):
        return None
    if r in CATEGORY_LABELS:
        return r
    for canon, keywords in _CATEGORY_RULES:
        if any(k in r for k in keywords):
            return canon
    return None
CATALOG_TTL = 300
TOOL_TTL = 300
PENDING_TTL = 900
TIMEOUT = 15.0
transport: httpx.AsyncBaseTransport | None = None   # tests swap in a fake server

_catalog_cache: dict[str, tuple[float, list[IntegrationOffer]]] = {}
_toolkit_cache: dict[str, tuple[float, IntegrationOffer]] = {}
_tool_schema_cache: dict[str, tuple[float, ToolDef]] = {}
_tool_search_cache: dict[str, tuple[float, list[ToolSummary]]] = {}
_pending: dict[str, dict] = {}
_state_cache: dict | None = None
_state_lock = asyncio.Lock()
_snapshot_cache: tuple[float, dict] | None = None
_snapshot_lock = asyncio.Lock()


def api_key() -> str:
    return (getattr(get_settings(), "composio_api_key", "") or "").strip()


def configured() -> bool:
    return bool(api_key())


def reset_cache() -> None:
    """Tests: drop all process caches (catalog, schemas, session state, pending connects, snapshot)."""
    global _state_cache, _snapshot_cache
    _catalog_cache.clear()
    _toolkit_cache.clear()
    _tool_schema_cache.clear()
    _tool_search_cache.clear()
    _pending.clear()
    _state_cache = None
    _snapshot_cache = None


class ComposioCatalog:
    id = "composio"
    name = "Composio"

    def configured(self) -> bool:
        return configured() or _read_snapshot() is not None

    def status(self) -> ProviderStatus:
        snap = _read_snapshot()
        if not configured() and snap is None:
            return ProviderStatus(self.id, self.name, False, "disabled", "COMPOSIO_API_KEY is not set")
        if snap is not None:
            detail = None if api_key() else "catalog snapshot only; COMPOSIO_API_KEY is not set"
            return ProviderStatus(self.id, self.name, True, "ready", detail)
        return ProviderStatus(self.id, self.name, True, "ready", None)

    async def search(self, query: str, limit: int = 5, category: str | None = None) -> list[IntegrationOffer]:
        snap = await ensure_snapshot()
        if snap is not None:
            return _search_snapshot(snap, query, limit, category)
        return await search_toolkits(query, limit)

    async def get(self, ref: str) -> IntegrationOffer | None:
        snap = await ensure_snapshot()
        if snap is not None:
            entry = next((x for x in snap["entries"] if x["slug"] == ref), None)
            if entry:
                return _snapshot_offer(entry)
            if not api_key():
                return None
        return await get_toolkit(ref)

    async def categories(self) -> list[dict]:
        snap = await ensure_snapshot()
        if not snap:
            return []
        counts: dict[str, int] = {}
        for e in snap["entries"]:
            c = e.get("category") or "other"
            counts[c] = counts.get(c, 0) + 1
        cats = snap.get("categories") or {}
        order = list(cats.items()) + [(k, "Other") for k in counts if k not in cats]
        return [{"id": k, "label": v, "count": counts.get(k, 0)} for k, v in order if counts.get(k, 0)]


def _headers() -> dict[str, str]:
    return {"x-api-key": api_key(), "User-Agent": "lgtm-bot/1 (integrations)"}


async def _request(method: str, path: str, *, params: dict | None = None, json_body: dict | None = None) -> dict:
    if not api_key():
        raise RuntimeError("COMPOSIO_API_KEY is not set")
    async with httpx.AsyncClient(timeout=TIMEOUT, transport=transport, headers=_headers()) as c:
        r = await c.request(method, f"{BASE_URL}{path}", params=params or None, json=json_body)
        if r.status_code == 429:
            raise RuntimeError("Composio rate limit reached (429); try again shortly.")
        if r.status_code == 404:
            return {}
        if r.status_code >= 400:
            detail = ""
            try:
                j = r.json()
                detail = str((j.get("error") or {}).get("message") or j.get("message") or "")[:160]
            except Exception:
                detail = r.text[:160]
            raise RuntimeError(f"Composio API error (HTTP {r.status_code}){': ' + detail if detail else ''}")
        return r.json() if r.content else {}


def _offer_from_toolkit(item: dict) -> IntegrationOffer:
    meta = item.get("meta") if isinstance(item.get("meta"), dict) else {}
    slug = str(item.get("slug") or "")
    name = str(item.get("name") or slug)
    desc = str(meta.get("description") or item.get("description") or "")
    cats = meta.get("categories") or []
    cat = ""
    if cats:
        first = cats[0]
        cat = first.get("slug", "") if isinstance(first, dict) else str(first)
    return IntegrationOffer(
        integration_key=canonical_key(slug, name),
        name=name,
        provider="composio",
        provider_ref=slug,
        connection_provider="composio",
        tagline=" ".join(desc.split())[:140],
        description=" ".join(desc.split())[:600],
        icon=meta.get("logo") or item.get("logo"),
        category=norm_key(cat) if cat else "other",
        publisher=str(item.get("app") or name),
        official=False,
        auth_kind="composio_link",
        signin=True,
        raw=item,
    )


def _s(v: Any, n: int) -> str:
    return " ".join(str(v).split())[:n] if isinstance(v, (str, int, float)) else ""


def _norm_cat(v: Any) -> str:
    if isinstance(v, dict):
        v = v.get("slug") or v.get("id") or v.get("name") or ""
    return norm_key(str(v)) if v else ""


def _snapshot_entry(e: Any) -> dict | None:
    if not isinstance(e, dict):
        return None
    slug = _s(e.get("slug"), 80)
    name = _s(e.get("name"), 80)
    if not slug or not name:
        return None
    cats = []
    raw_cats = (e.get("categories") if isinstance(e.get("categories"), list) else [])[:12]
    if e.get("category"):
        raw_cats = [e.get("category"), *raw_cats]
    for c in raw_cats:
        k = _canonical_category(c)
        if k and k not in cats:
            cats.append(k)
    cat = cats[0] if cats else "other"
    if cat not in cats:
        cats.insert(0, cat)
    tc = e.get("tools_count")
    try:
        tools_count = max(0, int(tc or 0))
    except (TypeError, ValueError):
        tools_count = 0
    return {
        "slug": slug, "name": name,
        "tagline": _s(e.get("tagline"), 140), "description": _s(e.get("description"), 600),
        "icon": _s(e.get("icon"), 400) or None,
        "category": cat, "categories": cats,
        "publisher": _s(e.get("publisher"), 80),
        "tools_count": tools_count,
        "auth_kind": _s(e.get("auth_kind"), 40) or "composio_link",
        "app_url": _s(e.get("app_url"), 400) or None,
    }


def _snapshot_offer(e: dict) -> IntegrationOffer:
    raw = {
        "slug": e["slug"], "name": e["name"], "app": e.get("publisher") or e["name"],
        "meta": {"description": e.get("description", ""), "logo": e.get("icon"), "categories": e.get("categories", []),
                 "tools_count": e.get("tools_count", 0), "app_url": e.get("app_url")},
    }
    return IntegrationOffer(
        integration_key=canonical_key(e["slug"], e["name"]),
        name=e["name"], provider="composio", provider_ref=e["slug"], connection_provider="composio",
        tagline=e.get("tagline", ""), description=e.get("description", ""), icon=e.get("icon"),
        category=e.get("category", "other"), publisher=e.get("publisher", ""), official=False,
        auth_kind=e.get("auth_kind", "composio_link"), signin=True, raw=raw,
    )


def _read_snapshot() -> dict | None:
    global _snapshot_cache
    try:
        if not SNAPSHOT_FILE.is_file():
            return None
        mtime = SNAPSHOT_FILE.stat().st_mtime
        if _snapshot_cache and _snapshot_cache[0] == mtime:
            return _snapshot_cache[1]
        raw = json.loads(SNAPSHOT_FILE.read_text("utf-8"))
        if not isinstance(raw, dict) or raw.get("schema") != SNAPSHOT_SCHEMA:
            return None
        cats: dict[str, str] = dict(CATEGORY_LABELS)
        entries = []
        for x in (raw.get("entries") if isinstance(raw.get("entries"), list) else [])[:5000]:
            n = _snapshot_entry(x)
            if n:
                entries.append(n)
        for e in entries:
            for c in e["categories"]:
                cats.setdefault(c, CATEGORY_LABELS.get(c, c.replace("-", " ").title()))
        cats.setdefault("other", "Other")
        snap = {"schema": SNAPSHOT_SCHEMA, "generated_at": raw.get("generated_at"), "categories": cats, "entries": entries}
        _snapshot_cache = (mtime, snap)
        return snap
    except Exception as e:
        log.warning("composio snapshot %s unusable: %s", SNAPSHOT_FILE, e)
        return None


def _write_snapshot(snap: dict, path: Path | None = None) -> None:
    global _snapshot_cache
    p = Path(path or SNAPSHOT_FILE)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(snap, ensure_ascii=False, separators=(",", ":")), "utf-8")
    tmp.replace(p)
    _snapshot_cache = None


async def _fetch_all_toolkits() -> list[dict]:
    items: list[dict] = []
    seen: set[str] = set()
    cursor: str | None = None
    for _ in range(50):
        params: dict[str, Any] = {"limit": 1000}
        if cursor:
            params["cursor"] = cursor
        j = await _request("GET", "/toolkits", params=params)
        page = j.get("items") if isinstance(j.get("items"), list) else (j.get("data") if isinstance(j.get("data"), list) else [])
        for it in page:
            if isinstance(it, dict) and it.get("slug") and it["slug"] not in seen:
                seen.add(str(it["slug"]))
                items.append(it)
        nxt = j.get("next_cursor")
        if not nxt or nxt == cursor or not page:
            break
        cursor = str(nxt)
    return items


async def fetch_snapshot() -> dict:
    """Build the catalog snapshot from the live v3.1 API (all toolkits; categories mapped to our canonical set)."""
    toolkits = await _fetch_all_toolkits()
    entries = []
    for item in toolkits:
        meta = item.get("meta") if isinstance(item.get("meta"), dict) else {}
        raw_cats = meta.get("categories") if isinstance(meta.get("categories"), list) else []
        desc = _s(meta.get("description") or item.get("description") or "", 600)
        entry = _snapshot_entry({
            "slug": item.get("slug"), "name": item.get("name") or item.get("slug"),
            "tagline": desc[:140], "description": desc,
            "icon": meta.get("logo") or item.get("logo"),
            "categories": raw_cats,
            "publisher": item.get("app") or item.get("name"),
            "tools_count": meta.get("tools_count") or 0,
            "auth_kind": "composio_link", "app_url": meta.get("app_url"),
        })
        if entry:
            entries.append(entry)
    cats = dict(CATEGORY_LABELS)
    cats.setdefault("other", "Other")
    return {"schema": SNAPSHOT_SCHEMA, "generated_at": datetime.now(timezone.utc).isoformat(), "categories": cats, "entries": entries}


async def build_and_save_snapshot(path: Path | None = None) -> dict:
    snap = await fetch_snapshot()
    _write_snapshot(snap, path)
    return snap


async def ensure_snapshot() -> dict | None:
    """Use the local snapshot (never rebuilt while it exists); if missing, build it once from the API and save it."""
    global _snapshot_cache
    snap = _read_snapshot()
    if snap is not None:
        return snap
    if not api_key():
        return None
    async with _snapshot_lock:
        snap = _read_snapshot()
        if snap is not None:
            return snap
        try:
            snap = await fetch_snapshot()
        except Exception as e:
            log.warning("composio snapshot build failed: %s", type(e).__name__)
            return None
        try:
            _write_snapshot(snap)
        except OSError as e:
            log.warning("could not save composio snapshot: %s", e)
        if SNAPSHOT_FILE.is_file():
            _snapshot_cache = (SNAPSHOT_FILE.stat().st_mtime, snap)
        return snap


def _search_snapshot(snap: dict, query: str, limit: int, category: str | None = None) -> list[IntegrationOffer]:
    entries = snap.get("entries", [])
    if category:
        entries = [e for e in entries if category in e.get("categories", []) or e.get("category") == category]
    q = (query or "").strip().lower()
    if len(q) >= 2:
        terms = [t for t in re.findall(r"[\w.-]+", q) if len(t) > 1] or [q]
        scored = []
        for i, e in enumerate(entries):
            name = e["name"].lower()
            hay = f"{e['name']} {e.get('tagline', '')} {e.get('description', '')} {e.get('publisher', '')} {' '.join(e.get('categories', []))}".lower()
            s = 0
            if q == name:
                s += 100
            elif name.startswith(q):
                s += 60
            elif q in name:
                s += 40
            s += sum(3 for t in terms if t in hay)
            if q in e.get("category", ""):
                s += 12
            if s:
                scored.append((s, i, e))
        scored.sort(key=lambda x: (-x[0], x[1]))
        entries = [e for _s, _i, e in scored]
    return [_snapshot_offer(e) for e in entries[:limit]]


async def search_toolkits(query: str, limit: int = 5) -> list[IntegrationOffer]:
    q = query.strip()
    key = f"{q.lower()}:{limit}"
    now = time.time()
    hit = _catalog_cache.get(key)
    if hit and now - hit[0] < CATALOG_TTL:
        return hit[1]
    params: dict[str, Any] = {"limit": max(1, min(limit, 50))}
    if q:
        params["search"] = q
    j = await _request("GET", "/toolkits", params=params)
    items = j.get("items") if isinstance(j.get("items"), list) else (j.get("data") or [])
    offers = [_offer_from_toolkit(x) for x in items if isinstance(x, dict) and x.get("slug")]
    _catalog_cache[key] = (now, offers)
    for o in offers:
        _toolkit_cache[o.provider_ref] = (now, o)
    return offers


async def get_toolkit(slug: str) -> IntegrationOffer | None:
    if not slug:
        return None
    now = time.time()
    hit = _toolkit_cache.get(slug)
    if hit and now - hit[0] < CATALOG_TTL:
        return hit[1]
    j = await _request("GET", f"/toolkits/{slug}")
    item = j.get("data") if isinstance(j.get("data"), dict) else j
    if not isinstance(item, dict) or not item.get("slug"):
        return None
    o = _offer_from_toolkit(item)
    _toolkit_cache[slug] = (now, o)
    return o


# ------------------------------------------------------------------ state (user_id + session_id)

async def _load_state() -> dict:
    global _state_cache
    if _state_cache is not None:
        return _state_cache
    async with _state_lock:
        if _state_cache is not None:
            return _state_cache
        async with SessionLocal() as s:
            row = await s.get(Setting, "composio")
            state = dict(row.value) if row and isinstance(row.value, dict) else {}
            if not state.get("user_id"):
                state["user_id"] = uuid.uuid4().hex
                if row:
                    row.value = state
                else:
                    s.add(Setting(key="composio", value=state))
                await s.commit()
        _state_cache = state
        return state


async def _save_state(state: dict) -> None:
    async with SessionLocal() as s:
        row = await s.get(Setting, "composio")
        if row:
            row.value = dict(state)
        else:
            s.add(Setting(key="composio", value=dict(state)))
        await s.commit()


@asynccontextmanager
async def _client():
    from composio import AsyncComposio
    async with AsyncComposio(api_key=api_key()) as client:
        yield client


async def _maybe_await(v):
    return await v if inspect.isawaitable(v) else v


async def _session(client, state: dict):
    sid = state.get("session_id")
    use = getattr(client, "use", None)
    if sid and use:
        try:
            sess = await _maybe_await(use(sid))
            if sess is not None:
                return sess
        except Exception:  # expired/deleted session: create a new one
            log.info("composio session %s unusable, creating a new one", sid)
    sess = await _maybe_await(client.create(user_id=state["user_id"]))
    new_id = getattr(sess, "session_id", None) or getattr(sess, "id", None)
    if new_id:
        state["session_id"] = str(new_id)
        await _save_state(state)
    return sess


@asynccontextmanager
async def _with_session():
    state = await _load_state()
    async with _client() as client:
        sess = await _session(client, state)
        yield sess


# ------------------------------------------------------------------ tool search / schemas / execution

def _to_dict(v: Any) -> Any:
    if isinstance(v, dict):
        return v
    if hasattr(v, "model_dump"):
        try:
            return v.model_dump()
        except Exception:
            pass
    if hasattr(v, "dict"):
        try:
            return v.dict()
        except Exception:
            pass
    if hasattr(v, "__dict__"):
        return {k: val for k, val in vars(v).items() if not k.startswith("_")}
    return v


def _toolkit_of(d: dict) -> str:
    """Toolkit slug from a tool payload: the REST API may return a string or an object like {"slug": "figma", ...}."""
    for key in ("toolkit_slug", "app", "toolkit"):
        v = d.get(key)
        if isinstance(v, dict):
            v = v.get("slug") or v.get("name")
        if v:
            return str(v)
    return ""


def _toolkit_matches(slug: str, toolkit: str) -> bool:
    if not toolkit:
        return True
    a = norm_key(slug)
    b = norm_key(toolkit)
    if a == b or a.startswith(b + "-") or a.startswith(b):
        return True
    compact = lambda s: s.replace("-", "")  # noqa: E731
    return compact(a).startswith(compact(b))


def _iter_tools(payload: Any) -> list[dict]:
    """Extract tool dicts from the various shapes a session.search / meta-tool result may have."""
    d = _to_dict(payload)
    if isinstance(d, list):
        return [x for x in (_to_dict(i) for i in d) if isinstance(x, dict)]
    if not isinstance(d, dict):
        return []
    out: list[dict] = []
    for key in ("tool_schemas",):
        v = d.get(key)
        if isinstance(v, dict):
            for slug, t in v.items():
                td = _to_dict(t)
                if isinstance(td, dict):
                    td = {"slug": td.get("slug") or slug, **td}
                    out.append(td)
        elif isinstance(v, list):
            out.extend(x for x in (_to_dict(i) for i in v) if isinstance(x, dict))
    for key in ("tools", "results", "items"):
        v = d.get(key)
        if isinstance(v, list):
            for x in v:
                xd = _to_dict(x)
                if isinstance(xd, dict):
                    # a search result item may nest the tool schema under "tool" / "function"
                    for nested in ("tool", "function"):
                        if isinstance(xd.get(nested), dict):
                            xd = {**xd, **_to_dict(xd[nested])}
                    out.append(xd)
        elif isinstance(v, dict):
            for slug, t in v.items():
                td = _to_dict(t)
                if isinstance(td, dict):
                    out.append({"slug": td.get("slug") or slug, **td})
    for key in ("data", "result"):
        v = d.get(key)
        if isinstance(v, (dict, list)):
            out.extend(_iter_tools(v))
    seen, uniq = set(), []
    for t in out:
        slug = str(t.get("slug") or t.get("name") or t.get("tool_slug") or "")
        if slug and slug not in seen:
            seen.add(slug)
            uniq.append(t)
    return uniq


def _tool_description(t: dict) -> str:
    desc = t.get("description") or ""
    if not desc and isinstance(t.get("function"), dict):
        desc = t["function"].get("description") or ""
    return " ".join(str(desc).split())[:160]


def _tool_readonly(t: dict) -> bool:
    for key in ("readonly", "read_only", "readOnlyHint"):
        if t.get(key):
            return True
    tags = t.get("tags") or t.get("hints") or []
    if isinstance(tags, str):
        tags = [tags]
    if isinstance(tags, list):
        flat = {str(x).lower() for x in tags}
        if any("readonly" in x or "read_only" in x for x in flat):
            return True
    return False


async def _session_search(sess, query: str) -> Any:
    search = getattr(sess, "search", None)
    if search:
        return await _maybe_await(search(query=query))
    execute_meta = getattr(sess, "execute_meta", None)
    if execute_meta:
        return await _maybe_await(execute_meta("COMPOSIO_SEARCH_TOOLS", arguments={"queries": [{"use_case": query}]}))
    return {}


async def search_tools(conn: dict, query: str, limit: int = 5) -> list[ToolSummary]:
    """Remote semantic/keyword search restricted to the connection's toolkit; returns names + short descriptions only."""
    ref = conn.get("provider_ref") or {}
    toolkit = str(ref.get("toolkit") or "")
    key = f"{toolkit}:{query.lower()}:{limit}"
    now = time.time()
    hit = _tool_search_cache.get(key)
    if hit and now - hit[0] < TOOL_TTL:
        return hit[1]
    try:
        async with _with_session() as sess:
            res = await asyncio.wait_for(_session_search(sess, query), timeout=TIMEOUT)
    except asyncio.TimeoutError:
        raise ToolError("Composio tool search timed out")
    except ToolError:
        raise
    except Exception as e:  # network/SDK errors are reported as a tool error, never crash the run
        raise ToolError(f"Composio tool search failed: {type(e).__name__}: {str(e)[:160]}") from None
    out: list[ToolSummary] = []
    seen = set()
    for t in _iter_tools(res):
        slug = str(t.get("slug") or t.get("name") or t.get("tool_slug") or "")
        if not slug or slug in seen:
            continue
        tk = _toolkit_of(t)
        if toolkit and tk and norm_key(tk) != norm_key(toolkit):
            continue
        if toolkit and not tk and not _toolkit_matches(slug, toolkit):
            # session search may return tools from every discoverable toolkit; keep only this connection's
            continue
        seen.add(slug)
        out.append(ToolSummary(name=slug, description=_tool_description(t)))
    out = out[:limit]
    _tool_search_cache[key] = (now, out)
    return out


async def _fetch_tool_schema(slug: str) -> dict:
    j = await _request("GET", f"/tools/{slug}")
    return j.get("data") if isinstance(j.get("data"), dict) else j


async def load_tools(conn: dict, names: list[str]) -> list[ToolDef]:
    """Resolve full schemas only for the requested tool slugs (lazy; cached in process)."""
    ref = conn.get("provider_ref") or {}
    toolkit = str(ref.get("toolkit") or "")
    now = time.time()
    out: list[ToolDef] = []
    for name in names:
        hit = _tool_schema_cache.get(name)
        if hit and now - hit[0] < TOOL_TTL:
            td = hit[1]
        else:
            try:
                raw = await asyncio.wait_for(_fetch_tool_schema(name), timeout=TIMEOUT)
            except asyncio.TimeoutError:
                raise ToolError(f"Composio tool schema lookup timed out for {name}") from None
            except Exception as e:
                raise ToolError(f"unknown tool in {conn.get('slug')}: {name} ({type(e).__name__}: {str(e)[:120]})") from None
            if not isinstance(raw, dict) or not (raw.get("slug") or raw.get("name")):
                raise ToolError(f"unknown tool in {conn.get('slug')}: {name}. Use mcp_search_tools to find names.")
            tk = _toolkit_of(raw)
            if toolkit and tk and norm_key(tk) != norm_key(toolkit):
                raise ToolError(f"unknown tools in {conn.get('slug')}: {name}. Use mcp_search_tools to find names.")
            data = {
                "name": name,
                "slug": raw.get("slug") or name,
                "description": raw.get("description") or "",
                "schema": raw.get("input_parameters") or raw.get("input_schema") or raw.get("parameters") or raw.get("schema") or {},
                "readonly": _tool_readonly(raw),
                "external_name": raw.get("slug") or name,
            }
            td = as_tool_def(data)
            _tool_schema_cache[name] = (now, td)
        out.append(td)
    return out


def _result_text(res: Any) -> str:
    d = _to_dict(res)
    result_type = (d.get("result_type") if isinstance(d, dict) else None) or getattr(res, "result_type", None)
    data = d.get("data") if isinstance(d, dict) else getattr(res, "data", None)
    if data is None and isinstance(d, dict):
        data = d.get("result")
    if result_type and str(result_type).lower() in ("failed", "blocked", "error"):
        msg = ""
        if isinstance(d, dict):
            msg = str(d.get("error") or d.get("message") or d.get("error_message") or "")
        if not msg and isinstance(data, dict):
            msg = str(data.get("error") or data.get("message") or "")
        raise ToolError(msg[:500] or f"Composio tool {result_type}")
    if isinstance(data, str):
        return data
    if data is None:
        data = d
    return json.dumps(data, ensure_ascii=False, default=str)


async def execute(conn: dict, tool: str, args: dict, timeout: float, output_limit: int) -> str:
    try:
        async with _with_session() as sess:
            res = await asyncio.wait_for(_maybe_await(sess.execute(tool, arguments=args)), timeout=max(timeout, 5))
    except asyncio.TimeoutError:
        raise ToolError(f"Composio tool timed out after {timeout:g}s") from None
    except ToolError:
        raise
    except Exception as e:
        name = type(e).__name__
        text = str(e)
        if "ToolInputRequired" in name:
            raise ToolError(f"The tool needs more input or confirmation: {text[:300]}") from None
        if "429" in text or "rate limit" in text.lower():
            raise ToolError("Composio rate limit reached; try again shortly.") from None
        raise ToolError(f"Composio tool failed: {name}: {text[:300]}") from None
    return truncate(_result_text(res), output_limit)


# ------------------------------------------------------------------ connections (Connect Link + status)

async def _toolkit_status(toolkit: str) -> dict:
    """Ask Composio for the connected account of this toolkit (ACTIVE = connected)."""
    state = await _load_state()
    j = await _request("GET", "/connected_accounts", params={"user_id": state["user_id"], "toolkit_slug": toolkit, "limit": 20})
    items = j.get("items") if isinstance(j.get("items"), list) else (j.get("data") if isinstance(j.get("data"), list) else [])
    for it in items:
        if not isinstance(it, dict):
            continue
        st = str(it.get("status") or "").upper()
        if st in ("ACTIVE", "CONNECTED"):
            return {"active": True, "status": st, "account_id": it.get("id") or it.get("nanoid")}
    status = str(items[0].get("status") or "") if items and isinstance(items[0], dict) else ""
    return {"active": False, "status": status or "not_connected", "account_id": None}


async def refresh_status(conn: dict) -> dict:
    ref = conn.get("provider_ref") or {}
    toolkit = str(ref.get("toolkit") or "")
    if not toolkit:
        return {"active": False, "status": "not_connected", "account_id": None}
    return await _toolkit_status(toolkit)


async def start_connect(toolkit: str, connection_id: str, redirect_uri: str | None) -> ConnectResult:
    """Create a hosted Connect Link via the SDK session; the user signs in at Composio and returns to our callback."""
    state = await _load_state()
    redirect_url: str | None = None
    try:
        async with _with_session() as sess:
            authorize = getattr(sess, "authorize", None)
            if authorize is None:
                raise RuntimeError("session.authorize unavailable")
            kwargs = {}
            if redirect_uri:
                kwargs["callback_url"] = redirect_uri
            req = await asyncio.wait_for(_maybe_await(authorize(toolkit, **kwargs)), timeout=TIMEOUT)
            d = _to_dict(req)
            if isinstance(d, dict):
                redirect_url = d.get("redirect_url") or d.get("redirectUrl") or d.get("url")
            redirect_url = redirect_url or getattr(req, "redirect_url", None) or getattr(req, "redirectUrl", None)
    except Exception as e:
        log.info("composio session.authorize failed (%s); falling back to connected-account link", type(e).__name__)
    if not redirect_url:
        body = {"user_id": state["user_id"], "toolkit": toolkit}
        if redirect_uri:
            body["callback_url"] = redirect_uri
        j = await _request("POST", "/connected_accounts/link", json_body=body)
        d = j.get("data") if isinstance(j.get("data"), dict) else j
        redirect_url = d.get("redirect_url") or d.get("auth_link") or d.get("url") if isinstance(d, dict) else None
    if not redirect_url:
        raise ToolError("Composio didn't return a Connect Link.")
    pending_id = secrets.token_urlsafe(24)
    _pending[pending_id] = {"connection_id": connection_id, "toolkit": toolkit, "user_id": state["user_id"], "at": time.time()}
    return ConnectResult(status="pending", redirect_url=str(redirect_url), pending_id=pending_id)


async def finish_connect(pending_id: str) -> ConnectResult:
    now = time.time()
    for k in [k for k, v in _pending.items() if now - v["at"] > PENDING_TTL]:
        _pending.pop(k, None)
    p = _pending.get(pending_id)
    if not p:
        return ConnectResult(status="error", error="This connection link expired or was already used. Start again.")
    st = await _toolkit_status(p["toolkit"])
    if st["active"]:
        _pending.pop(pending_id, None)
        return ConnectResult(status="connected", metadata={"connected_account_id": st["account_id"], "toolkit": p["toolkit"], "connection_id": p["connection_id"]})
    return ConnectResult(status="pending", metadata={"toolkit": p["toolkit"], "connection_id": p["connection_id"]})


async def delete_connected_account(conn: dict) -> None:
    ref = conn.get("provider_ref") or {}
    account_id = ref.get("connected_account_id")
    toolkit = str(ref.get("toolkit") or "")
    if not account_id and toolkit:
        try:
            st = await _toolkit_status(toolkit)
            account_id = st.get("account_id")
        except Exception:
            account_id = None
    if account_id:
        try:
            await _request("DELETE", f"/connected_accounts/{account_id}")
        except Exception as e:  # local removal must still work if the provider is unreachable
            log.warning("could not delete composio connected account %s: %s", account_id, type(e).__name__)
