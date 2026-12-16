"""Local snapshot of the official MCP Registry.

The registry's own docs ask consumers to behave like *aggregators*: scrape the list endpoint infrequently (about hourly), page with `limit`/`cursor`,
and keep their own copy (the registry gives no uptime or durability guarantees). So this module pages through `GET /v0.1/servers` in the background,
keeps the result in memory and answers searches locally. Consequences: searching is instant, it does not depend on the registry's own `search`
parameter, and an outage only means "the snapshot is stale", not "the screen is empty".

Everything in here is UNTRUSTED third-party metadata: never auto-connect, never render as HTML, always cap lengths.
"""
import asyncio
import logging
import time
from typing import Any

import httpx

log = logging.getLogger("registry")

URL = "https://registry.modelcontextprotocol.io/v0.1/servers"
PAGE = 100            # documented example page size
MAX_PAGES = 40        # hard stop: at most PAGE * MAX_PAGES entries are kept
TTL_OK = 3600         # refresh at most hourly (the registry's own guidance)
TTL_FAIL = 60         # after a failure, try again after a minute
OFFICIAL_META = "io.modelcontextprotocol.registry/official"


def _short(v: Any, n: int) -> str:
    return str(v or "")[:n]


def _launch(sv: dict) -> dict | None:
    """How THIS app could run the server: a remote URL (HTTP) or an npm / PyPI package (npx / uvx). OCI/NuGet/etc. are not runnable from our container -> None."""
    for rem in sv.get("remotes") or []:
        url = rem.get("url")
        if url and str(url).startswith("https://") and rem.get("type", "streamable-http") in ("streamable-http", "http"):
            headers = [h.get("name") for h in rem.get("headers") or [] if h.get("name")]
            return {"transport": "http", "command": None, "args": [], "url": _short(url, 300), "env": headers[:8]}
    for pkg in sv.get("packages") or []:
        kind = (pkg.get("registryType") or pkg.get("registry_type") or "").lower()
        ident = pkg.get("identifier")
        if not ident or (pkg.get("transport") or {}).get("type", "stdio") != "stdio":
            continue
        env = [e.get("name") for e in pkg.get("environmentVariables") or [] if e.get("name")][:8]
        if kind == "npm":
            return {"transport": "stdio", "command": "npx", "args": ["-y", _short(ident, 120)], "url": None, "env": env}
        if kind == "pypi":
            return {"transport": "stdio", "command": "uvx", "args": [_short(ident, 120)], "url": None, "env": env}
    return None


def _publisher(name: str) -> str:
    """Who publishes it, read from the reverse-DNS namespace: `com.microsoft/x` -> microsoft.com, `io.github.acme/x` -> github.com/acme.
    This is only the claimed namespace; this app does not verify ownership, so the UI shows it as plain text, not as a badge."""
    ns = name.split("/", 1)[0]
    if ns.startswith("io.github."):
        return "github.com/" + ns[len("io.github."):]
    parts = ns.split(".")
    return ".".join(reversed(parts)) if len(parts) >= 2 else ns


def _icon(sv: dict) -> str | None:
    for ic in sv.get("icons") or []:
        src = str(ic.get("src") or "")
        if src.startswith("https://") and len(src) <= 300:
            return src
    return None


def normalize(item: dict) -> tuple[dict, str, str] | None:
    """One registry list item -> (our shape, status, updated-at) or None when unusable."""
    sv = item.get("server", item)
    name = sv.get("name")
    if not name:
        return None
    meta = (item.get("_meta") or {}).get(OFFICIAL_META) or {}
    return ({
        "name": _short(name, 120),
        "title": _short(sv.get("title"), 80) or None,
        "description": _short(sv.get("description"), 300),
        "version": _short(sv.get("version"), 40) or None,
        "repository": _short((sv.get("repository") or {}).get("url"), 200) or None,
        "icon": _icon(sv),
        "publisher": _publisher(_short(name, 120)),
        "updated": str(meta.get("updatedAt") or meta.get("publishedAt") or "") or None,
        "launch": _launch(sv),
    }, str(meta.get("status") or "active"), str(meta.get("updatedAt") or meta.get("publishedAt") or ""))


def score(it: dict, q: str) -> int:
    """Higher = better. 0 = no match. Name and title weigh more than the description."""
    name, title, desc = it["name"].lower(), (it["title"] or "").lower(), it["description"].lower()
    short = name.rsplit("/", 1)[-1]
    s = 0
    if q == short or q == title:
        s += 100
    if short.startswith(q) or title.startswith(q):
        s += 50
    if q in short or q in title:
        s += 30
    if q in name:
        s += 15
    if q in desc:
        s += 5
    return s


class RegistryCache:
    def __init__(self, transport: httpx.AsyncBaseTransport | None = None, url: str = URL):
        self.items: list[dict] = []
        self.updated_at: float | None = None
        self.error: str | None = None
        self._next_try = 0.0
        self._task: asyncio.Task | None = None
        self._transport = transport
        self._url = url

    # -- state
    @property
    def state(self) -> str:
        if self.items:
            return "ready"
        if self._task and not self._task.done():
            return "loading"
        return "unavailable" if self.error else "loading"

    def kick(self) -> None:
        """Start a background refresh when the snapshot is missing or stale. Never blocks, never raises."""
        if (self._task and not self._task.done()) or time.monotonic() < self._next_try:
            return
        try:
            self._task = asyncio.get_running_loop().create_task(self.refresh())
        except RuntimeError:  # no running loop (sync caller)
            pass

    async def refresh(self) -> None:
        found: dict[str, tuple[dict, str]] = {}
        cursor: str | None = None
        try:
            async with httpx.AsyncClient(timeout=20, transport=self._transport, headers={"User-Agent": "personal-agent/1.0 (registry snapshot)"}) as c:
                for _ in range(MAX_PAGES):
                    params: dict[str, Any] = {"limit": PAGE}
                    if cursor:
                        params["cursor"] = cursor
                    res = await c.get(self._url, params=params)
                    res.raise_for_status()
                    body = res.json()
                    for raw in body.get("servers", []):
                        n = normalize(raw)
                        if not n or n[1] in ("deleted", "deprecated"):
                            continue
                        it, _status, upd = n
                        old = found.get(it["name"])
                        if not old or upd >= old[1]:   # the list can hold several versions of one server: keep the newest
                            found[it["name"]] = (it, upd)
                    cursor = (body.get("metadata") or {}).get("nextCursor")
                    if not cursor:
                        break
            # only what we can actually run; newest first
            ordered = sorted(found.values(), key=lambda t: t[1], reverse=True)
            self.items = [it for it, _ in ordered if it["launch"]]
            self.updated_at, self.error, self._next_try = time.time(), None, time.monotonic() + TTL_OK
            log.info("registry snapshot: %d runnable of %d servers", len(self.items), len(found))
        except Exception as e:  # keep the stale snapshot, remember why
            code = e.response.status_code if isinstance(e, httpx.HTTPStatusError) else None
            self.error = f"HTTP {code}" if code else type(e).__name__
            self._next_try = time.monotonic() + TTL_FAIL
            log.warning("registry refresh failed: %s (%s)", self.error, e)

    # -- queries
    def search(self, q: str, limit: int = 20) -> list[dict]:
        q = q.strip().lower()
        if not q:  # no query = browse: the most recently updated servers (the snapshot is already newest-first)
            return self.items[:limit]
        if len(q) < 2:
            return []
        hits = [(score(it, q), i, it) for i, it in enumerate(self.items)]
        hits = [h for h in hits if h[0] > 0]
        hits.sort(key=lambda h: (-h[0], h[1]))  # index = recency, used as tie-break
        return [it for _, _, it in hits[:limit]]


cache = RegistryCache()
