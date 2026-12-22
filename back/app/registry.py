"""The connector registry: one JSON file (format `lgtm-bot.registry/v1`, see docs/registry.md) kept outside this repo, usually a gist.

Where it comes from, in order:
  1. A copy on disk (REGISTRY_FILE, default /app/registry.json in Docker): the Docker build downloads REGISTRY_URL into it, and every
     successful download here rewrites it, so a restart without network still has a list.
  2. The URL: the one saved from the UI (setting "registry") wins over the REGISTRY_URL env var. Downloaded in the background when there
     is no copy yet, or when the copy is older than TTL_OK; right away when the user saves a new URL.

Everything in the file is UNTRUSTED third-party text: every field is capped and type-checked here, nothing is rendered as HTML, and
nothing is connected without the user's click.
"""
import asyncio
import hashlib
import json
import logging
import os
import re
import time
from pathlib import Path
from typing import Any

import httpx

log = logging.getLogger("registry")

SCHEMA = "lgtm-bot.registry/v1"
TTL_OK = 6 * 3600       # refresh a downloaded list at most every 6 hours
TTL_FAIL = 120          # after a failure, wait 2 minutes before trying again
MAX_BYTES = 12_000_000  # refuse anything bigger than this
MAX_ENTRIES = 5000
DEFAULT_FILE = Path(__file__).resolve().parent.parent / "registry.json"   # /app/registry.json in the container, back/registry.json locally
CACHE_DIR = Path(os.environ.get("REGISTRY_CACHE_DIR") or (Path(os.environ.get("REGISTRY_FILE") or DEFAULT_FILE).parent / "registry-cache"))

_SLUG = re.compile(r"[^a-z0-9-]+")


def _s(v: Any, n: int) -> str:
    return re.sub(r"\s+", " ", str(v)).strip()[:n] if isinstance(v, (str, int, float)) else ""


def _markdown(v: Any, n: int) -> str:
    """Long description: keep line breaks so Markdown (lists, headings, code) can render; collapse spaces inside a line."""
    if not isinstance(v, (str, int, float)):
        return ""
    s = str(v).replace("\r\n", "\n").replace("\r", "\n")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in s.split("\n")]
    return "\n".join(lines).strip()[:n]


def _url(v: Any) -> str | None:
    v = _s(v, 400)
    return v if v.startswith("https://") else None


def _strs(v: Any, n: int, each: int) -> list[str]:
    return [x for x in (_s(i, each) for i in (v if isinstance(v, list) else [])[:n]) if x]


def entry(e: Any, cats: dict[str, str]) -> dict | None:
    """One raw entry -> our capped, typed shape, or None when it can't be offered (no id/name, or no way to run it)."""
    if not isinstance(e, dict):
        return None
    eid = _SLUG.sub("-", _s(e.get("id"), 60).lower()).strip("-")
    name = _s(e.get("name"), 80)
    c = e.get("connect") if isinstance(e.get("connect"), dict) else {}
    transport = c.get("transport") if c.get("transport") in ("http", "sse", "stdio") else None
    url, command = _url(c.get("url")), _s(c.get("command"), 40)
    template = _s(c.get("url_template"), 300) or None
    if not eid or not name or not transport or (transport == "stdio" and not command) or (transport != "stdio" and not url and not template):
        return None
    auth = c.get("auth") if c.get("auth") in ("none", "oauth", "api_key") else "none"
    pub = e.get("publisher") if isinstance(e.get("publisher"), dict) else {}
    links = e.get("links") if isinstance(e.get("links"), dict) else {}
    cat = _s(e.get("category"), 30)
    return {
        "id": eid, "name": name, "tagline": _s(e.get("tagline"), 140), "description": _markdown(e.get("description"), 600), "icon": _url(e.get("icon")),
        "publisher": {"name": _s(pub.get("name"), 80), "url": _url(pub.get("url"))},
        "official": e.get("official") is True, "verified": _s(e.get("verified"), 20) or None,
        "category": cat if cat in cats else "other",
        "tools": _strs(e.get("tools"), 120, 80),
        "links": {k: _url(links.get(k)) for k in ("docs", "support", "privacy")},
        "connect": {
            "transport": transport, "url": url, "url_template": template, "auth": auth,
            "oauth_registration": c.get("oauth_registration") if c.get("oauth_registration") in ("dynamic", "client_required") else None,
            "headers": _strs(c.get("headers"), 8, 60), "setup": _s(c.get("setup"), 600) or None,
            "made_for": _s(c.get("made_for"), 20) or None,
            "command": command or None, "args": _strs(c.get("args"), 20, 200),
        },
    }


def parse(raw: Any) -> tuple[list[dict], dict[str, str], list[str]]:
    """Whole file -> (entries, categories, popular). Raises ValueError when it is not our format."""
    if not isinstance(raw, dict) or raw.get("schema") != SCHEMA or not isinstance(raw.get("entries"), list):
        raise ValueError(f"not a {SCHEMA} file")
    cats_raw = raw.get("categories") if isinstance(raw.get("categories"), dict) else {}
    cats = {_SLUG.sub("-", _s(k, 30).lower()): _s(v, 40) for k, v in list(cats_raw.items())[:60] if _s(k, 30)}
    cats.setdefault("other", "Other")
    out, seen = [], set()
    for e in raw["entries"][:MAX_ENTRIES]:
        n = entry(e, cats)
        if n and n["id"] not in seen:
            seen.add(n["id"])
            out.append(n)
    if not out:
        raise ValueError("the file has no usable entries")
    popular = [p for p in _strs(raw.get("popular"), 40, 60) if p in seen]
    return out, cats, popular


def score(e: dict, q: str) -> int:
    """Higher = better, 0 = no match. Name first, then tagline/publisher/category, then tools and description.
    A match from the company itself ranks above a look-alike; an endpoint built for another client ranks below."""
    name, s = e["name"].lower(), 0
    if q == name:
        s += 100
    elif name.startswith(q):
        s += 60
    elif q in name:
        s += 40
    if q in e["tagline"].lower() or q in e["publisher"]["name"].lower():
        s += 15
    if q == e["category"]:
        s += 12
    if any(q in t.lower() for t in e["tools"]):
        s += 8
    if q in e["description"].lower():
        s += 5
    if s:
        s += (20 if e["official"] else 0) - (20 if e["connect"]["made_for"] else 0)
    return max(s, 1) if s else 0


def cache_file_for(url: str) -> Path:
    """On-disk copy for a registry URL added from the UI (one file per URL, so several can coexist)."""
    h = hashlib.sha256(url.encode()).hexdigest()[:16]
    return CACHE_DIR / f"{h}.json"


class Registry:
    def __init__(self, file: Path | None = None, transport: httpx.AsyncBaseTransport | None = None):
        self.file = Path(file or os.environ.get("REGISTRY_FILE") or DEFAULT_FILE)
        self.source_kind = "env"
        self.env_url = (os.environ.get("REGISTRY_URL") or "").strip() or None
        self.ui_url: str | None = None
        self.items: list[dict] = []
        self.by_id: dict[str, dict] = {}
        self.categories: dict[str, str] = {}
        self.popular: list[str] = []
        self.updated_at: float | None = None     # when the list in memory was written (file mtime or download time)
        self.error: str | None = None
        self._next_try = 0.0
        self._task: asyncio.Task | None = None
        self._transport = transport
        self._load_file()

    @property
    def url(self) -> str | None:
        return self.ui_url or self.env_url

    @property
    def url_from(self) -> str | None:
        return "ui" if self.ui_url else "env" if self.env_url else None

    @property
    def state(self) -> str:
        if self.items:
            return "ready"
        if not self.url:
            return "unset"
        if self._task and not self._task.done():
            return "loading"
        return "unavailable" if self.error else "loading"

    def _apply(self, raw: Any, when: float) -> None:
        items, cats, popular = parse(raw)
        order = {k: i for i, k in enumerate(cats)}
        items.sort(key=lambda e: (not e["official"], bool(e["connect"]["made_for"])))   # stable: keeps the file's own order inside each group
        self.items, self.by_id, self.categories, self.popular = items, {e["id"]: e for e in items}, dict(sorted(cats.items(), key=lambda kv: order[kv[0]])), popular
        self.updated_at, self.error = when, None

    def _load_file(self) -> None:
        try:
            if self.file.is_file():
                self._apply(json.loads(self.file.read_text("utf-8")), self.file.stat().st_mtime)
                log.info("registry: %d entries from %s", len(self.items), self.file)
        except Exception as e:  # a bad copy on disk must not stop the server
            log.warning("registry file %s unusable: %s", self.file, e)

    def kick(self, force: bool = False) -> None:
        """Download in the background when there is a URL and the list is missing or old. Never blocks, never raises."""
        if not self.url or (self._task and not self._task.done()):
            return
        fresh = self.updated_at and time.time() - self.updated_at < TTL_OK
        if not force and (fresh or time.monotonic() < self._next_try):
            return
        try:
            self._task = asyncio.get_running_loop().create_task(self.refresh())
        except RuntimeError:
            pass

    async def refresh(self, url: str | None = None) -> bool:
        """Download `url` (default: the configured one) and swap it in. On any failure the current list stays and `error` says why."""
        url = url or self.url
        if not url:
            return False
        try:
            async with httpx.AsyncClient(timeout=30, follow_redirects=True, transport=self._transport, headers={"User-Agent": "lgtm-bot/1 (registry)"}) as c:
                res = await c.get(url)
                res.raise_for_status()
                if len(res.content) > MAX_BYTES:
                    raise ValueError("file too large")
                raw = res.json()
            self._apply(raw, time.time())
            self._next_try = 0.0
            try:   # keep a copy for restarts without network; a read-only disk is fine
                self.file.parent.mkdir(parents=True, exist_ok=True)
                tmp = self.file.with_suffix(".tmp")
                tmp.write_bytes(res.content)
                tmp.replace(self.file)
            except OSError:
                pass
            log.info("registry: %d entries from %s", len(self.items), url)
            return True
        except Exception as e:
            code = e.response.status_code if isinstance(e, httpx.HTTPStatusError) else None
            self.error = f"HTTP {code}" if code else (str(e)[:120] if isinstance(e, ValueError) else type(e).__name__)
            self._next_try = time.monotonic() + TTL_FAIL
            log.warning("registry download failed: %s", self.error)
            return False

    def search(self, q: str = "", category: str | None = None, limit: int = 60) -> tuple[list[dict], int]:
        items = [e for e in self.items if not category or e["category"] == category]
        q = q.strip().lower()
        if len(q) >= 2:
            hits = sorted(((score(e, q), i, e) for i, e in enumerate(items)), key=lambda h: (-h[0], h[1]))
            items = [e for s, _, e in hits if s > 0]
        return items[:limit], len(items)


class MultiRegistry:
    """Several JSON registry sources merged into one catalog (categories/popular/entries)."""

    def __init__(self):
        self.env_url = (os.environ.get("REGISTRY_URL") or "").strip() or None
        self.ui_urls: list[str] = []
        self.sources: list[Registry] = []
        self.items: list[dict] = []
        self.by_id: dict[str, dict] = {}
        self.categories: dict[str, str] = {}
        self.popular: list[str] = []
        self.updated_at: float | None = None
        self.error: str | None = None
        self._task: asyncio.Task | None = None
        self.configure(None)

    def configure(self, urls: list[str] | None, source_kind: str = "ui") -> None:
        """Set the UI-managed URL list; None/empty falls back to REGISTRY_URL."""
        self.sources = []
        if urls:
            self.ui_urls = list(urls)
            for url in urls:
                r = Registry(file=cache_file_for(url))
                r.ui_url = url
                r.env_url = None
                r.source_kind = source_kind
                self.sources.append(r)
        else:
            self.ui_urls = []
            if self.env_url:
                r = Registry()
                r.env_url = self.env_url
                r.ui_url = None
                r.source_kind = "env"
                self.sources.append(r)
        self._rebuild()

    def _rebuild(self) -> None:
        items: list[dict] = []
        by_id: dict[str, dict] = {}
        cats: dict[str, str] = {}
        popular: list[str] = []
        for src in self.sources:
            for e in src.items:
                if e["id"] in by_id:
                    continue
                items.append(e)
                by_id[e["id"]] = e
            for k, v in src.categories.items():
                cats.setdefault(k, v)
            for p in src.popular:
                if p in by_id and p not in popular:
                    popular.append(p)
        self.items, self.by_id, self.categories, self.popular = items, by_id, cats, popular
        times = [s.updated_at for s in self.sources if s.updated_at]
        self.updated_at = max(times) if times else None
        self.error = next((s.error for s in self.sources if s.error), None)

    @property
    def url(self) -> str | None:
        return self.sources[0].url if self.sources else None

    @property
    def url_from(self) -> str | None:
        return self.sources[0].url_from if self.sources else None

    @property
    def state(self) -> str:
        if self.items:
            return "ready"
        if not self.sources:
            return "unset"
        if self._task and not self._task.done():
            return "loading"
        if all(s.error for s in self.sources):
            return "unavailable"
        return "loading"

    def kick(self, force: bool = False) -> None:
        if not self.sources or (self._task and not self._task.done()):
            return
        need = []
        for s in self.sources:
            fresh = s.updated_at and time.time() - s.updated_at < TTL_OK
            if not force and (fresh or time.monotonic() < s._next_try):
                continue
            if s.url:
                need.append(s)
        if not need:
            return
        try:
            self._task = asyncio.get_running_loop().create_task(self._refresh(need))
        except RuntimeError:
            pass

    async def _refresh(self, sources: list[Registry]) -> None:
        await asyncio.gather(*(s.refresh() for s in sources), return_exceptions=True)
        self._rebuild()

    def source_configs(self) -> list[dict]:
        from datetime import datetime, timezone
        out = []
        for s in self.sources:
            out.append({
                "url": s.url or "",
                "source": s.source_kind,
                "state": s.state,
                "detail": s.error,
                "entries": len(s.items),
                "updated_at": datetime.fromtimestamp(s.updated_at, timezone.utc).isoformat() if s.updated_at else None,
            })
        return out

    def search(self, q: str = "", category: str | None = None, limit: int = 60) -> tuple[list[dict], int]:
        items = [e for e in self.items if not category or e["category"] == category]
        q = q.strip().lower()
        if len(q) >= 2:
            hits = sorted(((score(e, q), i, e) for i, e in enumerate(items)), key=lambda h: (-h[0], h[1]))
            items = [e for s, _, e in hits if s > 0]
        return items[:limit], len(items)


cache = MultiRegistry()
