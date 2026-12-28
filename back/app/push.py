"""Web Push fan-out and the fire-and-forget hook used by notifications and approvals.

This module is the only place outside routes/push.py that knows how to reach the user's devices, so notification sites
(app.notify, the agent's approval flow) never import a route module. All pushes are best-effort: a push failure is
logged and never breaks the run or the request that created the notification.
"""
import asyncio
import logging
from urllib.parse import urlsplit

from sqlalchemy import select

from . import webpush
from .config import get_settings
from .db import SessionLocal
from .models import PushSubscription, Workspace
from .workspace import current

log = logging.getLogger("push")
_running: set[asyncio.Task] = set()  # asyncio only holds weak references to tasks; without this a push can be collected before it is sent


def normalize_origin(value: str | None) -> str:
    """Canonical http(s) origin (scheme://host[:port]) or '' when the value is not an origin."""
    raw = (value or "").strip()
    if not raw:
        return ""
    try:
        u = urlsplit(raw)
    except ValueError:
        return ""
    if u.scheme not in ("http", "https") or not u.netloc:
        return ""
    return f"{u.scheme.lower()}://{u.netloc.lower()}"


def allowed_origins() -> set[str]:
    """Origins this deployment serves (FRONTEND_ORIGINS); subscriptions from any other origin are stale."""
    return {o for o in (normalize_origin(x) for x in get_settings().origins) if o}


def current_vapid_key() -> str:
    v = webpush.Vapid.from_settings()
    return v.public_key if v else ""


def active_conditions() -> list:
    """SQL conditions for subscriptions that belong to this app's current origins and VAPID key.
    Rows without an origin/key (created before those were tracked) are ignored until the device re-registers."""
    conds = [PushSubscription.active.is_(True), PushSubscription.origin != ""]
    origins = allowed_origins()
    if origins:
        conds.append(PushSubscription.origin.in_(origins))
    key = current_vapid_key()
    if key:
        conds.append(PushSubscription.vapid_key == key)
    return conds


def push_notification(title: str, body: str = "", link: str | None = None, tag: str | None = None) -> None:
    """Queue a push for a notification that was just stored. Safe to call from anywhere (fire and forget)."""
    payload = {"title": title[:120], "body": (body or "")[:300], "link": link or "/", "tag": tag or "notification"}
    try:
        task = asyncio.get_running_loop().create_task(_send(payload, current()))
        _running.add(task)
        task.add_done_callback(_running.discard)
    except RuntimeError:  # no event loop (scripts/tests): skip
        pass


async def _for_workspace(payload: dict, ws_id: str) -> dict:
    """With more than one Workspace, say which one it came from and let the app open the link there."""
    try:
        async with SessionLocal() as s:
            names = dict((await s.execute(select(Workspace.id, Workspace.name))).all())
    except Exception:  # noqa: BLE001 - a label must never stop the push
        return payload
    if len(names) < 2:
        return payload
    link = payload["link"]
    return {**payload, "title": f"[{names.get(ws_id, ws_id)}] {payload['title']}"[:120],
            "link": f"{link}{'&' if '?' in link else '?'}ws={ws_id}", "tag": f"{ws_id}:{payload['tag']}"}


async def _send(payload: dict, ws_id: str) -> None:
    try:
        await notify_devices(await _for_workspace(payload, ws_id))
    except Exception as e:  # noqa: BLE001 - a push failure must never break the caller
        log.warning("push notification failed: %s", e)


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
            rows = (await s.execute(select(PushSubscription).where(*active_conditions()))).scalars().all()
        if rows:
            res = await send_to_subs([_sub_dict(x) for x in rows], payload)
            if res["failed"] or res["removed"]:
                log.info("push result: %s", res)
    except Exception as e:  # noqa: BLE001 - a push failure must never break the run that triggered it
        log.warning("push fan-out failed: %s", e)
