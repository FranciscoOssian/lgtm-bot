import base64
import hashlib
import hmac
import json
import secrets
import time
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException, Security
from fastapi.security import APIKeyHeader

from .config import get_settings


@lru_cache(maxsize=8)
def _fernet_for(secret_key: str) -> Fernet:
    key = base64.urlsafe_b64encode(hashlib.sha256(secret_key.encode()).digest())
    return Fernet(key)


def _fernet() -> Fernet:
    return _fernet_for(get_settings().secret_key)


def encrypt(value: str | None) -> str | None:
    return _fernet().encrypt(value.encode()).decode() if value else None


def decrypt(token: str | None) -> str | None:
    if not token:
        return None
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken:
        return None


def encrypt_json(obj: dict | None) -> str | None:
    return encrypt(json.dumps(obj)) if obj else None


def decrypt_json(token: str | None) -> dict:
    raw = decrypt(token)
    return json.loads(raw) if raw else {}


def mask(secret: str | None) -> str:
    if not secret:
        return ""
    return "••••" + secret[-4:] if len(secret) > 8 else "••••"


_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False, description="Shared secret between the web app's server and this backend")


async def require_api_key(x_api_key: str | None = Security(_api_key_header)) -> None:
    x_api_key = x_api_key or ""
    if not hmac.compare_digest(x_api_key.encode(), get_settings().api_key.encode()):
        raise HTTPException(401, "invalid api key")


# --- short-lived single-use tickets (audio websocket) ---
_used: dict[str, float] = {}


def mint_ticket(ttl: int = 60) -> str:
    payload = f"{int(time.time()) + ttl}.{secrets.token_urlsafe(8)}"
    sig = hmac.new(get_settings().secret_key.encode(), payload.encode(), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


def consume_ticket(ticket: str) -> bool:
    try:
        exp, nonce, sig = ticket.split(".")
    except ValueError:
        return False
    payload = f"{exp}.{nonce}"
    good = hmac.new(get_settings().secret_key.encode(), payload.encode(), hashlib.sha256).hexdigest()
    now = time.time()
    for k in [k for k, v in _used.items() if v < now]:
        _used.pop(k, None)
    if not hmac.compare_digest(sig, good) or int(exp) < now or ticket in _used:
        return False
    _used[ticket] = int(exp)
    return True
