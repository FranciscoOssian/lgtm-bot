"""Bridge between the app's notification/approval events and Web Push.

Kept apart from routes/push.py so notification sites only import one tiny function. All pushes are best-effort:
a push failure is logged and never breaks the run or the request that created the notification.
"""
import asyncio
import logging

log = logging.getLogger("push")
_running: set[asyncio.Task] = set()  # asyncio only holds weak references to tasks; without this a push can be collected before it is sent


def push_notification(title: str, body: str = "", link: str | None = None, tag: str | None = None) -> None:
    """Queue a push for a notification that was just stored. Safe to call from anywhere (fire and forget)."""
    payload = {"title": title[:120], "body": (body or "")[:300], "link": link or "/", "tag": tag or "notification"}
    try:
        task = asyncio.get_running_loop().create_task(_send(payload))
        _running.add(task)
        task.add_done_callback(_running.discard)
    except RuntimeError:  # no event loop (scripts/tests): skip
        pass


async def _send(payload: dict) -> None:
    try:
        from .push import notify_devices
        await notify_devices(payload)
    except Exception as e:  # noqa: BLE001
        log.warning("push notification failed: %s", e)
