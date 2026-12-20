"""Pure schedule math shared by the scheduler and the task tools.

It has no dependency on the agent runtime or the database, so tools can import it at module top: the previous
placement in app/scheduler.py forced a lazy import because scheduler -> agent -> tools -> scheduler was a cycle.
"""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from croniter import croniter


def compute_next(t, after: datetime | None = None) -> datetime | None:
    """Next run time of a task in UTC; raises ValueError for an invalid schedule."""
    after = after or datetime.now(timezone.utc)
    if t.trigger_type == "once":
        if not t.run_at:
            raise ValueError("run_at required")
        return t.run_at
    if t.trigger_type == "cron":
        if not t.cron or not croniter.is_valid(t.cron):
            raise ValueError("invalid cron expression")
        try:
            tz = ZoneInfo(t.timezone or "UTC")
        except Exception:
            raise ValueError("unknown timezone")
        return croniter(t.cron, after.astimezone(tz)).get_next(datetime).astimezone(timezone.utc)
    if t.trigger_type in ("interval", "condition"):
        if not t.interval_seconds or t.interval_seconds < 300:
            raise ValueError("interval_seconds must be >= 300")
        return after + timedelta(seconds=t.interval_seconds)
    return None  # manual / event
