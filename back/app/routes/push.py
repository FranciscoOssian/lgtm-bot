"""Web Push: VAPID public key, device subscriptions, a test send, and the fan-out used by notifications."""
import logging
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import webpush
from ..config import get_settings
from ..db import SessionLocal, get_session
from ..models import PushSubscription
from ..schemas import Ok, PushConfigOut, PushSubscribeIn, PushSubscribeOut, PushTestResult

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
    return await send_to_subs([_sub_dict(x) for x in rows], {"title": "Test notification", "body": "Push is working on this device.", "link": "/settings/agent", "tag": "push-test"})


# ------------------------------------------------------------------ fan-out used by notifications/approvals
def _sub_dict(p: PushSubscription) -> dict:
    return {"id": p.id, "endpoint": p.endpoint, "p256dh": p.p256dh, "auth": p.auth}


async def send_to_subs(subs: list[dict], payload: dict) -> dict:
    """Send one payload to each subscription. Deactivates gone (404/410) subscriptions. Never raises."""
    v = webpush.Vapid.from_settings()
    if not v:
        return {"sent": 0, "failed": 0, "removed": 0, "errors": ["VAPID keys are not configured"]}
    sent = failed = removed = 0
    errors: list[str] = []
    for sub in subs:
        status, err = await webpush.send_one(sub, payload, v)
        if status is not None and 200 <= status < 300:
            sent += 1
        elif status in (404, 410):
            removed += 1
            try:
                async with SessionLocal() as s:
                    row = await s.get(PushSubscription, sub["id"])
                    if row:
                        row.active = False
                        row.last_error = f"gone ({status})"
                        await s.commit()
            except Exception as e:  # noqa: BLE001 - cleanup must never break the caller
                log.warning("push cleanup failed: %s", e)
        else:
            failed += 1
            errors.append(f"{status or 'network'}: {err}")
            try:
                async with SessionLocal() as s:
                    row = await s.get(PushSubscription, sub["id"])
                    if row:
                        row.last_error = (err or f"HTTP {status}")[:500]
                        await s.commit()
            except Exception:  # noqa: BLE001
                pass
    return {"sent": sent, "failed": failed, "removed": removed, "errors": errors[:5]}


async def notify_devices(payload: dict) -> None:
    """Best-effort push to every active device. Runs in the background; failures are logged, never raised."""
    try:
        async with SessionLocal() as s:
            rows = (await s.execute(select(PushSubscription).where(PushSubscription.active.is_(True)))).scalars().all()
        if rows:
            res = await send_to_subs([_sub_dict(x) for x in rows], payload)
            if res["failed"] or res["removed"]:
                log.info("push result: %s", res)
    except Exception as e:  # noqa: BLE001 - a push failure must never break the run that triggered it
        log.warning("push fan-out failed: %s", e)
