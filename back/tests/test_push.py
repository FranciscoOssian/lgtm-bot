"""Web Push: VAPID key generation, RFC 8291 encryption round-trip, and subscription/send behavior with a fake push service."""
import asyncio
import base64
import json
import os

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app import webpush


def b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def browser_keys():
    k = ec.generate_private_key(ec.SECP256R1())
    pub = k.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    auth = os.urandom(16)
    return k, b64u(pub), b64u(auth)


def decrypt_as_browser(body: bytes, priv, ua_pub: bytes, auth: bytes) -> bytes:
    salt, rs, idlen = body[:16], int.from_bytes(body[16:20], "big"), body[20]
    assert rs == 4096 and idlen == 65
    as_pub = body[21:21 + idlen]
    ct = body[21 + idlen:]
    as_key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), as_pub)
    shared = priv.exchange(ec.ECDH(), as_key)
    ikm = HKDF(hashes.SHA256(), 32, salt=auth, info=b"WebPush: info\x00" + ua_pub + as_pub).derive(shared)
    cek = HKDF(hashes.SHA256(), 16, salt=salt, info=b"Content-Encoding: aes128gcm\x00").derive(ikm)
    nonce = HKDF(hashes.SHA256(), 12, salt=salt, info=b"Content-Encoding: nonce\x00").derive(ikm)
    pt = AESGCM(cek).decrypt(nonce, ct, None)
    assert pt[-1] == 2  # RFC 8188 §2: data, then the last-record delimiter (checked against http_ece when this was fixed)
    return pt[:-1]


def test_generate_and_jwt():
    pub, priv = webpush.generate_keys()
    assert len(webpush.b64u_dec(pub)) == 65 and webpush.b64u_dec(pub)[0] == 4
    assert len(webpush.b64u_dec(priv)) == 32
    v = webpush.Vapid(pub, priv, "admin@example.com")
    assert v.subject == "mailto:admin@example.com"
    jwt = v.jwt("https://fcm.googleapis.com")
    h, p, s = jwt.split(".")
    assert json.loads(webpush.b64u_dec(h))["alg"] == "ES256"
    payload = json.loads(webpush.b64u_dec(p))
    assert payload["aud"] == "https://fcm.googleapis.com" and payload["sub"] == "mailto:admin@example.com"
    assert len(webpush.b64u_dec(s)) == 64


def test_payload_roundtrip():
    k, pub, auth = browser_keys()
    pt = json.dumps({"title": "Hello", "body": "Mundo", "link": "/c/1", "tag": "t"}).encode()
    body = webpush.encrypt_payload(pt, pub, auth)
    got = decrypt_as_browser(body, k, webpush.b64u_dec(pub), webpush.b64u_dec(auth))
    assert json.loads(got) == {"title": "Hello", "body": "Mundo", "link": "/c/1", "tag": "t"}


@pytest.mark.asyncio
async def test_send_one_status_and_errors(monkeypatch):
    k, pub, auth = browser_keys()
    v = webpush.Vapid(*webpush.generate_keys(), "mailto:a@b.c")

    class FakeResp:
        def __init__(self, code):
            self.status_code, self.text, self.reason_phrase = code, "nope", "Nope"

    class FakeClient:
        def __init__(self, code, fail=False):
            self.code, self.fail = code, fail
        async def __aenter__(self):
            return self
        async def __aexit__(self, *a):
            return False
        async def post(self, url, content=None, headers=None):
            assert headers["Content-Encoding"] == "aes128gcm" and headers["TTL"]
            assert headers["Authorization"].startswith("vapid t=")
            if self.fail:
                raise OSError("boom")
            return FakeResp(self.code)

    import app.webpush as wp
    for code, expected in [(201, (201, "")), (410, (410, "")), (500, (500, "nope"))]:
        monkeypatch.setattr(wp.httpx, "AsyncClient", lambda timeout, c=code: FakeClient(c))
        status, err = await wp.send_one({"endpoint": "https://push.example/abc", "p256dh": pub, "auth": auth}, {"title": "x"}, v)
        assert status == expected[0]
        if expected[1]:
            assert err == expected[1]
    monkeypatch.setattr(wp.httpx, "AsyncClient", lambda timeout: FakeClient(200, fail=True))
    status, err = await wp.send_one({"endpoint": "https://push.example/abc", "p256dh": pub, "auth": auth}, {"title": "x"}, v)
    assert status is None and "OSError" in err


@pytest.mark.asyncio
async def test_malformed_subscription_does_not_raise():
    v = webpush.Vapid(*webpush.generate_keys(), "mailto:a@b.c")
    status, err = await webpush.send_one({"endpoint": "https://push.example/x", "p256dh": "not-a-key", "auth": "!!"}, {"title": "t"}, v)
    assert status is None and err


@pytest.mark.asyncio
async def test_push_notification_queues_the_fan_out(monkeypatch):
    """push_notification is fire-and-forget and reaches app.push.notify_devices (not a route module)."""
    from app import push as push_service
    sent = []

    async def fake_notify(payload):
        sent.append(payload)

    monkeypatch.setattr(push_service, "notify_devices", fake_notify)
    push_service.push_notification("Task done", "All good", "/c/1", "task")
    await asyncio.gather(*list(push_service._running))
    assert sent == [{"title": "Task done", "body": "All good", "link": "/c/1", "tag": "task"}]


@pytest.mark.asyncio
async def test_push_notification_is_a_noop_without_an_event_loop():
    from app import push as push_service
    push_service.push_notification("x", "y")  # outside asyncio.run: must not raise
