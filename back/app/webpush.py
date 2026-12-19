"""Web Push (RFC 8030 + RFC 8291 + VAPID RFC 8292) with only httpx and cryptography — no extra dependency.

Encryption (aes128gcm):
  - ephemeral P-256 key pair per message
  - ECDH shared secret with the subscription's p256dh key → HKDF (RFC 5869) with the auth secret → IKM
  - content encryption key + nonce → AES-128-GCM (pad delimiter + plaintext)
  - body: salt(16) | rs(4, big-endian) | idlen(1)=65 | ephemeral pubkey(65) | AES-GCM(plaintext | 0x02) + tag
VAPID:
  - ES256 JWT (aud = origin of the endpoint, exp = now + 12 h, sub = mailto:…)
  - Authorization: vapid t=<jwt>, k=<base64url uncompressed public key>
"""
from __future__ import annotations

import base64
import json
import os
import time
from datetime import datetime, timedelta, timezone

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from .config import get_settings

RECORD_SIZE = 4096
TTL = 86400  # seconds the push service keeps a message for an offline device (24 h)


def b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def b64u_dec(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


# ------------------------------------------------------------------ VAPID key material
def generate_keys() -> tuple[str, str]:
    """Return (public_key_b64url, private_key_b64url). Private is an EC P-256 scalar, public is uncompressed point."""
    priv = ec.generate_private_key(ec.SECP256R1())
    pub = priv.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    num = priv.private_numbers().private_value
    return b64u(pub), b64u(num.to_bytes(32, "big"))


def _load_private(private_b64: str) -> ec.EllipticCurvePrivateKey:
    raw = b64u_dec(private_b64)
    if len(raw) == 32:
        return ec.derive_private_key(int.from_bytes(raw, "big"), ec.SECP256R1())
    # tolerate a PEM private key pasted by hand
    return serialization.load_pem_private_key(private_b64.encode(), password=None)


def _public_bytes(priv: ec.EllipticCurvePrivateKey) -> bytes:
    return priv.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


class Vapid:
    """VAPID credentials. `public_key` is the b64url uncompressed point the browser needs to subscribe."""

    def __init__(self, public_key: str, private_key: str, subject: str):
        self.public_key = public_key
        self.private_key = private_key
        self.subject = subject if subject.startswith(("mailto:", "https://")) else f"mailto:{subject}"

    @classmethod
    def from_settings(cls) -> "Vapid | None":
        st = get_settings()
        if st.vapid_private_key and st.vapid_public_key:
            return cls(st.vapid_public_key.strip(), st.vapid_private_key.strip(), st.vapid_subject.strip() or "mailto:admin@localhost")
        return None

    def jwt(self, aud: str) -> str:
        """ES256 JWT for a push endpoint's origin."""
        priv = _load_private(self.private_key)
        header = {"typ": "JWT", "alg": "ES256"}
        payload = {"aud": aud, "exp": int(time.time()) + 12 * 3600, "sub": self.subject}
        signing = b64u(json.dumps(header, separators=(",", ":")).encode()) + "." + b64u(json.dumps(payload, separators=(",", ":")).encode())
        der = priv.sign(signing.encode(), ec.ECDSA(hashes.SHA256()))
        r, s = decode_dss_signature(der)
        sig = r.to_bytes(32, "big") + s.to_bytes(32, "big")
        return signing + "." + b64u(sig)


# ------------------------------------------------------------------ payload encryption (RFC 8291)
def _hkdf(secret: bytes, salt: bytes, info: bytes, length: int) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt, info=info).derive(secret)


def encrypt_payload(plaintext: bytes, p256dh_b64: str, auth_b64: str) -> bytes:
    """Encrypt a payload for one subscription (aes128gcm content encoding)."""
    ua_public = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), b64u_dec(p256dh_b64))
    auth_secret = b64u_dec(auth_b64)
    as_priv = ec.generate_private_key(ec.SECP256R1())
    as_public = _public_bytes(as_priv)
    ecdh = as_priv.exchange(ec.ECDH(), ua_public)  # 32 bytes
    # RFC 8291 §3.3: IKM = HKDF(auth_secret, ecdh, "WebPush: info\0" || ua_public || as_public, 32)
    ikm = _hkdf(ecdh, auth_secret, b"WebPush: info\x00" + b64u_dec(p256dh_b64) + as_public, 32)
    salt = os.urandom(16)
    cek = _hkdf(ikm, salt, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(ikm, salt, b"Content-Encoding: nonce\x00", 12)
    # single record (RFC 8188 §2): data, THEN the delimiter 0x02 (= last record). Before this was the other way round and no
    # browser could decrypt it, so every push was silently dropped.
    ciphertext = AESGCM(cek).encrypt(nonce, plaintext + b"\x02", None)
    header = salt + RECORD_SIZE.to_bytes(4, "big") + bytes([len(as_public)]) + as_public
    return header + ciphertext


# ------------------------------------------------------------------ sending
async def send_one(sub: dict, payload: dict, vapid: Vapid, *, ttl: int = TTL, timeout: float = 10.0) -> tuple[int | None, str]:
    """Send one push message. Returns (http_status_or_None, error_text). 404/410 means the subscription is gone."""
    endpoint = sub["endpoint"]
    try:  # everything that depends on the subscription is in here: one malformed one must not stop the others
        body = encrypt_payload(json.dumps(payload, ensure_ascii=False).encode(), sub["p256dh"], sub["auth"])
        url = httpx.URL(endpoint)
        headers = {
            "TTL": str(ttl),
            "Content-Encoding": "aes128gcm",
            "Content-Type": "application/octet-stream",
            "Authorization": f"vapid t={vapid.jwt(f'{url.scheme}://{url.host}')}, k={vapid.public_key}",
        }
        async with httpx.AsyncClient(timeout=timeout) as c:
            res = await c.post(endpoint, content=body, headers=headers)
        return res.status_code, "" if res.status_code < 400 else (res.text or res.reason_phrase or "")[:300]
    except Exception as e:  # network error, DNS, timeout: never break the caller
        return None, f"{type(e).__name__}: {str(e)[:200]}"
