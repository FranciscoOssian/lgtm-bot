"""Independent scheduler + background worker. Decides WHEN a task runs; the agent runtime decides HOW."""
import asyncio
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from croniter import croniter
from sqlalchemy import select
from .agent import start_run
from .core import agent_paused, emit_event, main_conversation_id
from .db import SessionLocal
from .routes.push_hooks import push_notification
from .models import Conversation, Message, Notification, Task, TaskRun

MAX_FAILURES = 3
RUN_TIMEOUT = 1200


def _utc() -> datetime:
    return datetime.now(timezone.utc)


def compute_next(t: Task, after: datetime | None = None) -> datetime | None:
    after = after or _utc()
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


async def recover() -> None:
    async with SessionLocal() as s:
        for r in (await s.execute(select(TaskRun).where(TaskRun.status == "running"))).scalars():
            r.status, r.error, r.finished_at = "failed", "interrupted by backend restart", _utc()
        for t in (await s.execute(select(Task).where(Task.status == "running"))).scalars():
            t.status = "pending" if t.trigger_type != "once" else "failed"
        await s.commit()


async def run_task(task_id: str, trigger: str = "schedule") -> str | None:
    async with SessionLocal() as s:
        t = await s.get(Task, task_id)
        if not t:
            return None
        conv = Conversation(title=f"Task: {t.title}", kind="task")
        s.add(conv)
        await s.flush()
        tr = TaskRun(task_id=t.id, conversation_id=conv.id)
        s.add(tr)
        t.status, t.last_run_at = "running", _utc()
        await s.commit()
        prompt, mi, tb, model, tz, deliver, title = t.prompt, t.max_iterations, t.token_budget, t.model_config_id, t.timezone, t.deliver, t.title
        cond = t.trigger_type == "condition"
    await emit_event("task", task_id, "task_run_start", {"run": tr.id, "trigger": trigger})
    error, output, usage = None, "", {}
    try:
        run = await start_run(conv.id, prompt, headless=True, model_id=model, max_iter=mi, token_budget=tb, task_run_id=tr.id, tz=tz)
        await asyncio.wait_for(run.task, RUN_TIMEOUT)
        output, usage = run.final_text, run.usage
        if run.stop_reason not in ("completed", None):
            error = f"stopped: {run.stop_reason}"
    except Exception as e:
        error = f"{type(e).__name__}: {str(e)[:300]}"
    async with SessionLocal() as s:
        t, tr = await s.get(Task, task_id), await s.get(TaskRun, tr.id)
        tr.status, tr.output, tr.error, tr.usage, tr.finished_at = ("failed" if error else "completed"), output, error, usage, _utc()
        if error:
            t.failures += 1
            t.status = "failed"
            if t.failures >= MAX_FAILURES and t.trigger_type != "manual":
                t.enabled = False
                s.add(Notification(title=f"Task disabled: {t.title}", body=f"{MAX_FAILURES} consecutive failures. Last: {error}", link="/tasks"))
                push_notification(f"Task disabled: {t.title}", f"{MAX_FAILURES} consecutive failures. Last: {error}", "/tasks", "task-disabled")
        else:
            t.failures = 0
            t.status = "completed" if t.trigger_type in ("once", "manual", "event") else "pending"
            if not (cond and "NO_ACTION" in output) and output.strip():
                if deliver == "main":  # the agent "messages you first" in the continuous thread
                    mid = await main_conversation_id(s)
                    s.add(Message(conversation_id=mid, role="assistant", text=f"**{title}**\n\n{output}", model_label="background"))
                link = "/chat" if deliver == "main" else f"/c/{tr.conversation_id}"
                s.add(Notification(title=t.title, body=output[:1500], link=link))
                push_notification(t.title, output[:300], link, "task")
        await s.commit()
    await emit_event("task", task_id, "task_run_end", {"run": tr.id, "error": error})
    return tr.id


async def tick() -> None:
    now = _utc()
    async with SessionLocal() as s:
        if await agent_paused(s):
            return
        due = (await s.execute(select(Task).where(Task.enabled.is_(True), Task.next_run_at <= now, Task.status != "running")
                               .with_for_update(skip_locked=True).limit(5))).scalars().all()
        for t in due:
            t.status = "running"
            try:
                t.next_run_at = compute_next(t, now) if t.trigger_type != "once" else None
            except ValueError:
                t.next_run_at, t.enabled = None, False
        await s.commit()
        ids = [t.id for t in due]
    for i in ids:
        asyncio.create_task(run_task(i))


async def run_worker() -> None:
    await recover()
    while True:
        try:
            await tick()
        except Exception as e:
            await emit_event("system", None, "scheduler_error", {"error": f"{type(e).__name__}: {str(e)[:200]}"})
        await asyncio.sleep(5)
