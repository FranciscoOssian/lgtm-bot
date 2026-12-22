"""Web Push routes: VAPID public key, device subscriptions and a test send.

The fan-out lives in app/push.py (it has no HTTP concerns and is called from the agent and from notifications).
"""
import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import push as push_service
from .. import webpush
from ..db import get_session
from ..models import PushSubscription
from ..schemas import (
    Ok,
    PushConfigOut,
    PushSubscribeIn,
    PushSubscribeOut,
    PushTestResult,
    PushUnsubscribeIn,
)

r = APIRouter()
log = logging.getLogger("push")


def _sub_out(p: PushSubscription) -> dict:
    return {"id": p.id, "label": p.label, "created_at": p.created_at.isoformat(), "last_seen_at": p.last_seen_at.isoformat()}


def _valid_sub(b: PushSubscribeIn) -> tuple[str, str]:
    endpoint = b.endpoint.strip()
    if not endpoint.startswith("https://"):
        raise HTTPException(422, "endpoint must be an https URL")
    p256dh, auth = (b.keys.get("p256dh") or "").strip(), (b.keys.get("auth") or "").strip()
    if not p256dh or not auth:
        raise HTTPException(422, "keys.p256dh and keys.auth are required")
    return p256dh, auth


@r.get("/push/config", response_model=PushConfigOut, summary="Web Push availability, VAPID public key, device count and whether this device is subscribed")
async def push_config(endpoint: str | None = Query(None, max_length=2000, description="This device's push endpoint (subscription.toJSON().endpoint) to check `subscribed` for"),
                       s: AsyncSession = Depends(get_session)):
    v = webpush.Vapid.from_settings()
    n = len((await s.execute(select(PushSubscription).where(*push_service.active_conditions()))).scalars().all())
    subscribed = False
    if endpoint and endpoint.strip():
        row = (await s.execute(select(PushSubscription).where(PushSubscription.endpoint == endpoint.strip(),
                                                               *push_service.active_conditions()))).scalar_one_or_none()
        subscribed = row is not None
    return {"enabled": v is not None, "public_key": v.public_key if v else "", "devices": n, "subscribed": subscribed}


@r.post("/push/subscribe", response_model=PushSubscribeOut, summary="Register or refresh this device's push subscription")
async def push_subscribe(b: PushSubscribeIn, s: AsyncSession = Depends(get_session)):
    v = webpush.Vapid.from_settings()
    if not v:
        raise HTTPException(409, "Web Push is not configured on the server (set VAPID_PRIVATE_KEY and VAPID_PUBLIC_KEY)")
    p256dh, auth = _valid_sub(b)
    endpoint = b.endpoint.strip()
    origin = push_service.normalize_origin(b.origin)
    if not origin:
        raise HTTPException(422, "origin must be an http(s) origin (window.location.origin)")
    allowed = push_service.allowed_origins()
    if allowed and origin not in allowed:
        raise HTTPException(422, f"Push notifications only work from this app's own addresses. Add {origin} to FRONTEND_ORIGINS.")
    device_id = b.device_id.strip()[:80] or None
    rows = list((await s.execute(select(PushSubscription))).scalars())
    row = next((r for r in rows if r.endpoint == endpoint), None)
    if not row:
        row = PushSubscription(endpoint=endpoint)
        s.add(row)
    row.p256dh, row.auth = p256dh, auth
    row.label = b.label.strip() or row.label or "Device"
    row.user_agent = b.user_agent.strip()[:300]
    row.origin = origin
    row.device_id = device_id
    row.vapid_key = v.public_key
    row.active = True
    row.last_seen_at = datetime.now(timezone.utc)
    row.last_error = None
    valid_origins = allowed or {origin}
    for other in rows:
        if other is row:
            continue
        # Stale rows: old deployment address, old VAPID key, or a legacy row that never recorded its origin.
        stale_scope = (not other.origin) or (other.origin not in valid_origins) or (other.vapid_key != v.public_key)
        # Same browser profile re-subscribed with a rotated endpoint: keep only the new one.
        rotated = bool(device_id and other.device_id == device_id and other.origin == origin)
        if stale_scope or rotated:
            await s.delete(other)
    await s.commit()
    return _sub_out(row)


async def _delete_subscription(endpoint: str, s: AsyncSession) -> None:
    rows = (await s.execute(select(PushSubscription).where(PushSubscription.endpoint == endpoint.strip()))).scalars().all()
    for row in rows:
        await s.delete(row)
    await s.commit()


@r.delete("/push/subscribe", response_model=Ok, summary="Remove a device subscription (by endpoint query parameter)")
async def push_unsubscribe(endpoint: str = Query(..., max_length=2000), s: AsyncSession = Depends(get_session)):
    await _delete_subscription(endpoint, s)
    return {"ok": True}


@r.post("/push/unsubscribe", response_model=Ok, summary="Remove a device subscription (endpoint in the JSON body; for navigator.sendBeacon on page hide)")
async def push_unsubscribe_body(b: PushUnsubscribeIn, s: AsyncSession = Depends(get_session)):
    await _delete_subscription(b.endpoint, s)
    return {"ok": True}


@r.post("/push/test", response_model=PushTestResult, summary="Send a test notification to every active device")
async def push_test(s: AsyncSession = Depends(get_session)):
    rows = (await s.execute(select(PushSubscription).where(*push_service.active_conditions()))).scalars().all()
    if not rows:
        raise HTTPException(404, "no active push subscription; enable notifications on this device first")
    return await push_service.send_to_subs([push_service._sub_dict(x) for x in rows],
                                           {"title": "Test notification", "body": "Push is working on this device.", "link": "/settings/agent", "tag": "push-test"})
