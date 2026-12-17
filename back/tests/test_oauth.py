"""Sign-in for remote MCP servers against a fake service (no network, no DB): discovery from the 401, dynamic registration,
PKCE checked by the service, code -> tokens, refresh before expiry, manual client for services without registration, expired links."""
import asyncio
import base64
import hashlib
import time
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from app import oauth

MCP = "https://mcp.svc.test/mcp"
AUTH = "https://auth.svc.test"


class FakeService:
    def __init__(self, dcr=True):
        self.dcr, self.codes, self.registered, self.refreshes, self.token_forms = dcr, {}, [], 0, []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        u = str(req.url)
        if req.method == "POST" and u == MCP:
            return httpx.Response(401, headers={"WWW-Authenticate": 'Bearer resource_metadata="https://mcp.svc.test/.well-known/oauth-protected-resource/mcp"'})
        if u == "https://mcp.svc.test/.well-known/oauth-protected-resource/mcp":
            return httpx.Response(200, json={"resource": MCP, "authorization_servers": [AUTH], "scopes_supported": ["read", "write"]})
        if u == AUTH + "/.well-known/oauth-authorization-server":
            meta = {"issuer": AUTH, "authorization_endpoint": AUTH + "/authorize", "token_endpoint": AUTH + "/token", "code_challenge_methods_supported": ["S256"]}
            if self.dcr:
                meta["registration_endpoint"] = AUTH + "/register"
            return httpx.Response(200, json=meta)
        if u == AUTH + "/register":
            import json
            body = json.loads(req.content)
            self.registered.append(body)
            return httpx.Response(201, json={"client_id": f"dyn-{len(self.registered)}", "redirect_uris": body["redirect_uris"]})
        if u == AUTH + "/token":
            f = {k: v[0] for k, v in parse_qs(req.content.decode()).items()}
            self.token_forms.append(f)
            if f["grant_type"] == "authorization_code":
                want = self.codes.pop(f["code"], None)
                got = base64.urlsafe_b64encode(hashlib.sha256(f["code_verifier"].encode()).digest()).rstrip(b"=").decode()
                if not want or want != got:
                    return httpx.Response(400, json={"error": "invalid_grant", "error_description": "PKCE mismatch"})
                return httpx.Response(200, json={"access_token": "at-1", "refresh_token": "rt-1", "expires_in": 3600, "token_type": "Bearer"})
            if f["grant_type"] == "refresh_token" and f["refresh_token"] == "rt-1":
                self.refreshes += 1
                return httpx.Response(200, json={"access_token": f"at-r{self.refreshes}", "expires_in": 3600})
            return httpx.Response(400, json={"error": "invalid_grant"})
        return httpx.Response(404)

    def authorize(self, url: str) -> str:
        """What the user's browser does: sign in, get a code back. Returns the code."""
        q = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
        assert q["code_challenge_method"] == "S256" and q["resource"] == MCP
        code = "code-" + q["state"][:6]
        self.codes[code] = q["code_challenge"]
        return code


@pytest.fixture
def svc(monkeypatch):
    store: dict[str, str] = {}

    class Row:
        def __init__(self, server_id, data_enc):
            self.server_id, self.data_enc = server_id, data_enc

    class Sess:
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def get(self, _model, key): return store.get(key)
        def add(self, row): store[row.server_id] = row
        async def commit(self): pass
        async def delete(self, row): store.pop(row.server_id, None)

    monkeypatch.setattr(oauth, "SessionLocal", Sess)
    monkeypatch.setattr(oauth, "McpOAuth", Row)
    oauth._pending.clear()
    s = FakeService()
    monkeypatch.setattr(oauth, "transport", httpx.MockTransport(s))
    return s, store


def test_full_signin_and_refresh(svc):
    s, store = svc
    ru = "https://pc.tail1.ts.net/oauth/callback"
    url = asyncio.run(oauth.start("srv1", MCP, ru))
    assert url.startswith(AUTH + "/authorize?") and s.registered[0]["redirect_uris"] == [ru] and s.registered[0]["token_endpoint_auth_method"] == "none"
    assert "scope=read+write" in url
    q = parse_qs(urlsplit(url).query)
    code = s.authorize(url)
    assert asyncio.run(oauth.finish(q["state"][0], code)) == "srv1"
    assert asyncio.run(oauth.bearer("srv1")) == "at-1"
    assert "at-1" not in store["srv1"].data_enc                       # tokens are stored encrypted
    # close to expiry -> refreshed, and the old refresh token is kept when the service doesn't send a new one
    data = oauth.decrypt_json(store["srv1"].data_enc); data["token"]["expires_at"] = time.time() + 10; store["srv1"].data_enc = oauth.encrypt_json(data)
    assert asyncio.run(oauth.bearer("srv1")) == "at-r1"
    assert oauth.decrypt_json(store["srv1"].data_enc)["token"]["refresh_token"] == "rt-1"
    # a second sign-in from another address registers again (dynamic clients are tied to their redirect URIs)
    asyncio.run(oauth.start("srv1", MCP, "http://localhost:3000/oauth/callback"))
    assert len(s.registered) == 2
    assert asyncio.run(oauth.bearer("no-signin")) is None


def test_link_used_twice_and_wrong_verifier(svc):
    s, _ = svc
    url = asyncio.run(oauth.start("srv1", MCP, "http://localhost:3000/oauth/callback"))
    state = parse_qs(urlsplit(url).query)["state"][0]
    s.codes["forged"] = "not-the-challenge"
    with pytest.raises(oauth.OAuthError, match="PKCE"):
        asyncio.run(oauth.finish(state, "forged"))
    with pytest.raises(oauth.OAuthError, match="expired or was already used"):
        asyncio.run(oauth.finish(state, "anything"))


def test_service_without_registration_needs_own_client(svc, monkeypatch):
    s, _ = svc
    s.dcr = False
    with pytest.raises(oauth.OAuthError) as e:
        asyncio.run(oauth.start("g1", MCP, "http://localhost:3000/oauth/callback"))
    assert e.value.code == "client_required"
    url = asyncio.run(oauth.start("g1", MCP, "http://localhost:3000/oauth/callback", client_id="my-client", client_secret="shh"))
    code = s.authorize(url)
    asyncio.run(oauth.finish(parse_qs(urlsplit(url).query)["state"][0], code))
    assert s.token_forms[-1]["client_id"] == "my-client" and s.token_forms[-1]["client_secret"] == "shh"
