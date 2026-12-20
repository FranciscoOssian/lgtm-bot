"""Web Push routes: VAPID public key, device subscriptions and a test send.

The fan-out lives in app/push.py (it has no HTTP concerns and is called from the agent and from notifications).
"""
import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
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


@r.get("/push/config", response_model=PushConfigOut, summary="Web Push availability, VAPID public key and device count")
async def push_config(s: AsyncSession = Depends(get_session)):
    v = webpush.Vapid.from_settings()
    n = len((await s.execute(select(PushSubscription).where(PushSubscription.active.is_(True)))).scalars().all())
    return {"enabled": v is not None, "public_key": v.public_key if v else "", "devices": n}


@r.post("/push/subscribe", response_model=PushSubscribeOut, summary="Register or refresh this device's push subscription")
async def push_subscribe(b: PushSubscribeIn, s: AsyncSession = Depends(get_session)):
    if not webpush.Vapid.from_settings():
        raise HTTPException(409, "Web Push is not configured on the server (set VAPID_PRIVATE_KEY and VAPID_PUBLIC_KEY)")
    p256dh, auth = _valid_sub(b)
    row = (await s.execute(select(PushSubscription).where(PushSubscription.endpoint == b.endpoint.strip()))).scalar_one_or_none()
    if not row:
        row = PushSubscription(endpoint=b.endpoint.strip())
        s.add(row)
    row.p256dh, row.auth = p256dh, auth
    row.label = b.label.strip() or row.label or "Device"
    row.user_agent = b.user_agent.strip()[:300]
    row.active = True
    row.last_seen_at = datetime.now(timezone.utc)
    row.last_error = None
    await s.commit()
    return _sub_out(row)


@r.delete("/push/subscribe", response_model=Ok, summary="Remove a device subscription (by endpoint)")
async def push_unsubscribe(endpoint: str, s: AsyncSession = Depends(get_session)):
    rows = (await s.execute(select(PushSubscription).where(PushSubscription.endpoint == endpoint))).scalars().all()
    for row in rows:
        await s.delete(row)
    await s.commit()
    return {"ok": True}


@r.post("/push/test", response_model=PushTestResult, summary="Send a test notification to every active device")
async def push_test(s: AsyncSession = Depends(get_session)):
    rows = (await s.execute(select(PushSubscription).where(PushSubscription.active.is_(True)))).scalars().all()
    if not rows:
        raise HTTPException(404, "no active push subscription; enable notifications on this device first")
    return await push_service.send_to_subs([push_service._sub_dict(x) for x in rows],
                                           {"title": "Test notification", "body": "Push is working on this device.", "link": "/settings/agent", "tag": "push-test"})
