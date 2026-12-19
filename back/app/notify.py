"""One place that creates a user notification: the in-app row (bell, Inbox) and the Web Push for it.

Call it with the session you are already writing to, so the row commits together with the rest of that change.
The push is queued (fire and forget, see routes/push_hooks.py) and can never fail the caller.
"""
from sqlalchemy.ext.asyncio import AsyncSession

from .models import Notification
from .routes.push_hooks import push_notification


def notify(s: AsyncSession, title: str, body: str = "", link: str | None = None, tag: str = "notification") -> None:
    s.add(Notification(title=title[:120], body=body[:2000], link=link))
    push_notification(title, body, link, tag)
