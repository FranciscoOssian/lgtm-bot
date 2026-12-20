"""MCP client. One short-lived connection per operation (robust, simple; slower for stdio servers - documented)."""
import asyncio
from contextlib import asynccontextmanager

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from ..security import decrypt_json
from .base import ToolError, truncate

try:  # mcp 1.x
    from mcp.client.streamable_http import streamablehttp_client as _http_v1
except ImportError:
    _http_v1 = None
    from mcp.client.streamable_http import streamable_http_client as _http_v2


@asynccontextmanager
async def _open(server: dict):
    secrets = decrypt_json(server.get("env_enc"))
    if server["transport"] == "http" and server.get("id"):
        from .. import oauth
        try:
            tok = await oauth.bearer(server["id"])
        except oauth.OAuthError as e:
            raise ToolError(str(e)) from None
        if tok:
            secrets = {**secrets, "Authorization": f"Bearer {tok}"}
    if server["transport"] == "stdio":
        params = StdioServerParameters(command=server["command"], args=server.get("args") or [], env=secrets or None)
        cm = stdio_client(params)
    elif _http_v1:
        cm = _http_v1(server["url"], headers=secrets or None)
    else:
        import httpx2  # mcp 2.x takes a preconfigured http client
        cm = _http_v2(server["url"], http_client=httpx2.AsyncClient(headers=secrets or {}, timeout=60))
    async with cm as streams:
        async with ClientSession(streams[0], streams[1]) as session:
            await session.initialize()
            yield session


async def list_tools(server: dict, timeout: int = 90) -> list[dict]:
    async def go():
        async with _open(server) as s:
            res = await s.list_tools()
            out = []
            for t in res.tools:
                ann = getattr(t, "annotations", None)
                out.append({"name": t.name, "description": (t.description or "")[:600], "schema": (getattr(t, "inputSchema", None) or getattr(t, "input_schema", None) or {"type": "object", "properties": {}}),
                            "readonly": bool(getattr(ann, "readOnlyHint", None) or getattr(ann, "read_only_hint", None)) if ann else False})
            return out
    return await asyncio.wait_for(go(), timeout)


async def call_tool(server: dict, name: str, args: dict, timeout: int, limit: int) -> str:
    async def go():
        async with _open(server) as s:
            return await s.call_tool(name, args)
    try:
        res = await asyncio.wait_for(go(), timeout)
    except asyncio.TimeoutError:
        raise ToolError(f"MCP tool timed out after {timeout}s")
    parts = []
    for c in res.content:
        parts.append(c.text if getattr(c, "type", "") == "text" else f"[{getattr(c, 'type', 'content')} omitted]")
    text = truncate("\n".join(parts), limit)
    if getattr(res, "isError", None) or getattr(res, "is_error", False):
        raise ToolError(text or "MCP tool returned an error")
    return text


def root_cause(e: BaseException) -> str:
    """Unwrap anyio/asyncio ExceptionGroups into a readable message."""
    while isinstance(e, BaseExceptionGroup) and e.exceptions:
        e = e.exceptions[0]
    if isinstance(e, ToolError):
        return str(e)[:300]
    if " 401 " in f" {e} " or "401 Unauthorized" in str(e):
        return "The service turned the request down (401). Sign in again."
    return f"{type(e).__name__}: {str(e)[:300]}"
