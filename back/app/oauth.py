"""Sign-in (OAuth 2.1) for remote MCP servers, as the MCP authorization spec describes it.

Flow, split across two requests because the user leaves the app to sign in:
  start(server, redirect_uri)  discover who authorises this server (RFC 9728 protected-resource metadata -> RFC 8414 server metadata),
                               register this app when the server allows it (RFC 7591 dynamic registration) or use the client ID/secret
                               the user typed, make a PKCE pair, remember it under a random `state`, return the sign-in URL.
  finish(state, code)          swap the code for tokens and store them, encrypted, next to the server.
  bearer(server_id)            the access token for a call, refreshed shortly before it expires.

Secrets (client secret, tokens) live only in the backend, encrypted with SECRET_KEY like provider keys. Pending sign-ins are kept in
memory for 10 minutes: a restart in the middle of a sign-in just means signing in again.
"""
import asyncio
import base64
import hashlib
import secrets
import time
from typing import Any
from urllib.parse import urlencode, urlsplit

import httpx
from sqlalchemy import select

from .db import SessionLocal
from .models import McpOAuth
from .security import decrypt_json, encrypt_json

PENDING_TTL = 600
REFRESH_EARLY = 90          # refresh this many seconds before the token expires
CLIENT_NAME = "lgtm-bot"
_pending: dict[str, dict] = {}
_locks: dict[str, asyncio.Lock] = {}
transport: httpx.AsyncBaseTransport | None = None     # tests swap in a fake server


class OAuthError(Exception):
    """`code` lets the UI react: 'client_required' = ask for a client ID/secret; 'signin_required' = sign in (again)."""
    def __init__(self, msg: str, code: str = "error"):
        super().__init__(msg)
        self.code = code


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=20, follow_redirects=True, transport=transport, headers={"User-Agent": "lgtm-bot/1 (oauth)", "Accept": "application/json"})


async def _json(c: httpx.AsyncClient, url: str) -> dict | None:
    try:
        r = await c.get(url)
        return r.json() if r.status_code == 200 else None
    except Exception:
        return None


def _resource_metadata_hint(www_auth: str) -> str | None:
    """`WWW-Authenticate: Bearer resource_metadata="https://…"` -> the URL."""
    for part in www_auth.replace("Bearer ", "", 1).split(","):
        k, _, v = part.strip().partition("=")
        if k.strip() == "resource_metadata" and v:
            return v.strip().strip('"')
    return None


async def discover(mcp_url: str) -> dict:
    """Endpoints and the resource identifier for one MCP server. Raises OAuthError when nothing usable is found."""
    p = urlsplit(mcp_url)
    origin, path = f"{p.scheme}://{p.netloc}", p.path.rstrip("/")
    async with _client() as c:
        prm = None
        try:   # an unauthenticated request should answer 401 with a pointer to the metadata
            r = await c.post(mcp_url, json={"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": CLIENT_NAME, "version": "1"}}},
                             headers={"Accept": "application/json, text/event-stream"})
            hint = _resource_metadata_hint(r.headers.get("www-authenticate", "")) if r.status_code == 401 else None
            if hint:
                prm = await _json(c, hint)
        except Exception:
            pass
        prm = prm or await _json(c, f"{origin}/.well-known/oauth-protected-resource{path}") or await _json(c, f"{origin}/.well-known/oauth-protected-resource")
        issuer = ((prm or {}).get("authorization_servers") or [origin])[0]
        a = urlsplit(issuer)
        a_origin, a_path = f"{a.scheme}://{a.netloc}", a.path.rstrip("/")
        meta = None
        for u in ([f"{a_origin}/.well-known/oauth-authorization-server{a_path}", f"{a_origin}/.well-known/openid-configuration{a_path}", f"{issuer.rstrip('/')}/.well-known/openid-configuration"]
                  if a_path else [f"{a_origin}/.well-known/oauth-authorization-server", f"{a_origin}/.well-known/openid-configuration"]):
            meta = await _json(c, u)
            if meta:
                break
    if not meta and not prm:   # older servers: the spec's default endpoints on the server's own origin
        meta = {"issuer": origin, "authorization_endpoint": f"{origin}/authorize", "token_endpoint": f"{origin}/token", "registration_endpoint": f"{origin}/register"}
    if not meta or not meta.get("authorization_endpoint") or not meta.get("token_endpoint"):
        raise OAuthError("This server doesn't say where to sign in.")
    if "S256" not in (meta.get("code_challenge_methods_supported") or ["S256"]):
        raise OAuthError("This server doesn't support PKCE (S256), which sign-in requires.")
    for k in ("authorization_endpoint", "token_endpoint", "registration_endpoint"):
        if meta.get(k) and not str(meta[k]).startswith("https://") and urlsplit(str(meta[k])).hostname not in ("localhost", "127.0.0.1"):
            raise OAuthError("This server's sign-in endpoints are not HTTPS.")
    return {"issuer": meta.get("issuer") or issuer, "authorization_endpoint": meta["authorization_endpoint"], "token_endpoint": meta["token_endpoint"],
            "registration_endpoint": meta.get("registration_endpoint"), "auth_methods": meta.get("token_endpoint_auth_methods_supported") or [],
            "resource": (prm or {}).get("resource") or mcp_url, "scopes": (prm or {}).get("scopes_supported") or []}


async def register(d: dict, redirect_uri: str) -> dict:
    if not d.get("registration_endpoint"):
        raise OAuthError("This service needs its own OAuth client: create one at the service and enter its ID and secret.", "client_required")
    body = {"client_name": CLIENT_NAME, "redirect_uris": [redirect_uri], "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"],
            "token_endpoint_auth_method": "none"}
    async with _client() as c:
        r = await c.post(d["registration_endpoint"], json=body)
    if r.status_code >= 400 or "client_id" not in (r.json() if r.content else {}):
        raise OAuthError(f"The service refused to register this app (HTTP {r.status_code}). It may only accept clients it knows; enter your own client ID and secret.", "client_required")
    j = r.json()
    return {"client_id": j["client_id"], "client_secret": j.get("client_secret"), "redirect_uris": [redirect_uri], "kind": "dynamic"}


def _pkce() -> tuple[str, str]:
    v = secrets.token_urlsafe(64)
    return v, base64.urlsafe_b64encode(hashlib.sha256(v.encode()).digest()).rstrip(b"=").decode()


async def _load(s, server_id: str) -> tuple[Any, dict]:
    row = await s.get(McpOAuth, server_id)
    return row, decrypt_json(row.data_enc) if row else {}


async def _save(s, server_id: str, row, data: dict) -> None:
    if row:
        row.data_enc = encrypt_json(data)
    else:
        s.add(McpOAuth(server_id=server_id, data_enc=encrypt_json(data)))
    await s.commit()


async def start(server_id: str, mcp_url: str, redirect_uri: str, client_id: str | None = None, client_secret: str | None = None, scope: str | None = None) -> str:
    """Prepare a sign-in and return the URL to send the browser to."""
    now = time.time()
    for k in [k for k, v in _pending.items() if now - v["at"] > PENDING_TTL]:
        _pending.pop(k, None)
    d = await discover(mcp_url)
    async with SessionLocal() as s:
        row, data = await _load(s, server_id)
        client = data.get("client") or {}
        if client_id:
            client = {"client_id": client_id.strip(), "client_secret": (client_secret or "").strip() or None, "redirect_uris": [redirect_uri], "kind": "manual"}
        elif not client or client.get("issuer") != d["issuer"] or (client.get("kind") == "dynamic" and redirect_uri not in client.get("redirect_uris", [])):
            client = await register(d, redirect_uri)   # a dynamic client is tied to its redirect URIs: register again for a new address
        client["issuer"] = d["issuer"]
        if scope is not None:
            data["scope"] = scope.strip() or None
        data.update(endpoints=d, client=client)
        await _save(s, server_id, row, data)
    verifier, challenge = _pkce()
    state = secrets.token_urlsafe(32)
    _pending[state] = {"server_id": server_id, "verifier": verifier, "redirect_uri": redirect_uri, "at": now}
    q = {"response_type": "code", "client_id": client["client_id"], "redirect_uri": redirect_uri, "state": state, "code_challenge": challenge,
         "code_challenge_method": "S256", "resource": d["resource"]}
    sc = data.get("scope") or " ".join(d["scopes"])
    if sc:
        q["scope"] = sc
    if "accounts.google.com" in d["authorization_endpoint"]:
        q.update(access_type="offline", prompt="consent")   # Google returns a refresh token only when asked like this
    sep = "&" if "?" in d["authorization_endpoint"] else "?"
    return d["authorization_endpoint"] + sep + urlencode(q)


async def _token_request(data: dict, form: dict) -> dict:
    d, cl = data["endpoints"], data["client"]
    form = {**form, "client_id": cl["client_id"], "resource": d["resource"]}
    auth = None
    if cl.get("client_secret"):
        if "client_secret_basic" in d.get("auth_methods", []) and "client_secret_post" not in d.get("auth_methods", []):
            auth = (cl["client_id"], cl["client_secret"])
        else:
            form["client_secret"] = cl["client_secret"]
    async with _client() as c:
        r = await c.post(d["token_endpoint"], data=form, auth=auth)
    try:
        j = r.json()
    except Exception:
        j = {}
    if r.status_code >= 400 or "access_token" not in j:
        why = j.get("error_description") or j.get("error") or f"HTTP {r.status_code}"
        raise OAuthError(f"The service refused the sign-in: {str(why)[:200]}", "signin_required")
    return {"access_token": j["access_token"], "refresh_token": j.get("refresh_token"), "token_type": j.get("token_type", "Bearer"),
            "expires_at": time.time() + int(j["expires_in"]) if j.get("expires_in") else None, "scope": j.get("scope")}


async def finish(state: str, code: str) -> str:
    """Swap the code for tokens. Returns the server id."""
    p = _pending.pop(state, None)
    if not p or time.time() - p["at"] > PENDING_TTL:
        raise OAuthError("This sign-in link expired or was already used. Start again.", "signin_required")
    async with SessionLocal() as s:
        row, data = await _load(s, p["server_id"])
        if not data.get("client"):
            raise OAuthError("Sign-in data is missing. Start again.", "signin_required")
        tok = await _token_request(data, {"grant_type": "authorization_code", "code": code, "redirect_uri": p["redirect_uri"], "code_verifier": p["verifier"]})
        data["token"] = tok
        await _save(s, p["server_id"], row, data)
    return p["server_id"]


async def bearer(server_id: str) -> str | None:
    """Access token for a call; None when this server has no sign-in. Raises OAuthError('signin_required') when it must be redone."""
    lock = _locks.setdefault(server_id, asyncio.Lock())
    async with lock, SessionLocal() as s:
        row, data = await _load(s, server_id)
        tok = data.get("token")
        if not row:
            return None
        if not tok:
            raise OAuthError("Sign in to use this connector.", "signin_required")
        if tok.get("expires_at") and tok["expires_at"] - REFRESH_EARLY < time.time():
            if not tok.get("refresh_token"):
                raise OAuthError("The sign-in expired. Sign in again.", "signin_required")
            new = await _token_request(data, {"grant_type": "refresh_token", "refresh_token": tok["refresh_token"]})
            new["refresh_token"] = new.get("refresh_token") or tok["refresh_token"]   # many servers keep the same refresh token
            data["token"] = tok = new
            await _save(s, server_id, row, data)
        return tok["access_token"]


async def status(server_ids: list[str]) -> dict[str, dict]:
    """{server_id: {"signed_in": bool, "client": "dynamic"|"manual"|None}} for servers that use sign-in."""
    if not server_ids:
        return {}
    async with SessionLocal() as s:
        rows = (await s.execute(select(McpOAuth).where(McpOAuth.server_id.in_(server_ids)))).scalars().all()
    out = {}
    for r in rows:
        d = decrypt_json(r.data_enc)
        out[r.server_id] = {"signed_in": bool(d.get("token")), "client": (d.get("client") or {}).get("kind")}
    return out


async def forget(server_id: str) -> None:
    async with SessionLocal() as s:
        row = await s.get(McpOAuth, server_id)
        if row:
            await s.delete(row)
            await s.commit()
