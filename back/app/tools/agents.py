"""Subagent tools: spawn a hidden background agent, message parent/child, list and stop agents.

Every cap counts agents that are running NOW: a finished agent frees its slot, so a long-lived chat never locks up."""
import asyncio
from datetime import datetime, timezone

from sqlalchemy import func, select

from .. import mailbox, runtime, side
from ..config import get_settings
from ..db import SessionLocal
from ..models import Conversation, Message, Usage, uid
from .base import ToolContext, ToolError

_SIDE_TASKS: set[asyncio.Task] = set()  # keep a reference so a side-question task is not garbage-collected


async def _tree_agents(s, root: str) -> list[Conversation]:
    return list((await s.execute(select(Conversation).where(Conversation.kind == "agent", Conversation.root_id == root))).scalars().all())


def _check_slots(agents: list[Conversation]) -> None:
    limit = get_settings().max_concurrent_agents
    running = sum(1 for c in agents if c.agent_status == "running")
    if running >= limit:
        raise ToolError(f"too many concurrent agents running ({running}/{limit}); wait for one to finish")


async def _check_budget(s, root: str, agents: list[Conversation]) -> None:
    """Agent spend since the user last spoke in the root chat: stops a runaway chain of agents waking each other,
    without ever locking the chat for good."""
    if not agents:
        return
    since = (await s.execute(select(func.max(Message.created_at)).where(Message.conversation_id == root, Message.role == "user"))).scalar_one_or_none()
    q = select(func.coalesce(func.sum(Usage.input_tokens - Usage.cached_tokens + Usage.output_tokens), 0)).where(
        Usage.conversation_id.in_([c.id for c in agents]))
    if since is not None:
        q = q.where(Usage.ts >= since)
    spent = (await s.execute(q)).scalar_one() or 0
    budget = get_settings().agent_tree_token_budget
    if spent >= budget:
        raise ToolError(f"agent token budget for this request reached ({int(spent)}/{budget}); ask the user before delegating more")


async def _set_status(conv_id: str, status: str) -> None:
    async with SessionLocal() as s:
        c = await s.get(Conversation, conv_id)
        if c is not None:
            c.agent_status = status
            await s.commit()


async def spawn_agent(a, ctx: ToolContext):
    st = get_settings()
    title, task, context = str(a.get("title") or ""), str(a.get("task") or ""), str(a.get("context") or "")
    integrations = a.get("integrations") or []
    if isinstance(integrations, str):
        integrations = [integrations]
    max_depth = getattr(st, "max_agent_depth", 2)
    if ctx.depth >= max_depth:
        raise ToolError(f"maximum agent depth reached ({max_depth}); do this work yourself")
    for slug in integrations:
        srv = ctx.mcp_servers.get(slug)
        if not srv:
            raise ToolError(f"unknown or disconnected integration '{slug}'")
        if (srv.get("provider") or "mcp") != "mcp" or not (srv.get("tools_cache") or []):
            raise ToolError(f"integration '{slug}' cannot be delegated to a subagent; do it yourself")
    root = ctx.root_id or ctx.conversation_id
    async with SessionLocal() as s:
        agents = await _tree_agents(s, root)
        _check_slots(agents)
        await _check_budget(s, root, agents)
        child = Conversation(title=title[:120], kind="agent", parent_id=ctx.conversation_id, root_id=root, depth=ctx.depth + 1,
                             agent_status="running", agent_config={"integrations": list(integrations)})
        s.add(child)
        await s.commit()
        child_id = child.id
    try:
        await runtime.start_run(child_id, f"TASK:\n{task}\n\nCONTEXT:\n{context}", headless=True, model_id=ctx.model_id, tz=ctx.tz)
    except Exception as e:  # noqa: BLE001 - an agent that never started must not hold a slot as "running"
        await _set_status(child_id, "failed")
        raise ToolError(f"the agent could not start: {e}") from e
    return child_id


async def list_agents(a, ctx: ToolContext):
    async with SessionLocal() as s:
        rows = (await s.execute(select(Conversation).where(Conversation.parent_id == ctx.conversation_id, Conversation.kind == "agent")
                                .order_by(Conversation.created_at))).scalars().all()
        now = datetime.now(timezone.utc)
        lines = []
        for c in rows:
            msg = (await s.execute(select(Message).where(Message.conversation_id == c.id, Message.role == "assistant")
                                   .order_by(Message.seq.desc()).limit(1))).scalar_one_or_none()
            current = None
            if msg and msg.tool_calls:
                for call in reversed(msg.tool_calls):
                    if call.get("result") is None:
                        current = call.get("name")
                        break
            todos = "; ".join(f"[{t.get('status')}] {t.get('content')}" for t in (c.todos or [])) or "-"
            elapsed = int((now - c.created_at).total_seconds()) if c.created_at else 0
            lines.append(f"- id={c.id} | {c.title} | {c.agent_status or 'unknown'} | tool={current or '-'} | todos={todos} | elapsed={elapsed}s")
    return "\n".join(lines) or "no agents"


async def send_message(a, ctx: ToolContext):
    to = str(a.get("to") or "")
    text = str(a.get("text") or "")
    kind = a.get("kind") or "info"
    if kind not in ("info", "question"):
        raise ToolError("kind must be info or question")
    reply_to = a.get("reply_to") or None
    async with SessionLocal() as s:
        me = await s.get(Conversation, ctx.conversation_id)
        target = None
        if to == "parent":
            if me is not None and me.parent_id:
                target = await s.get(Conversation, me.parent_id)
        elif to:
            cand = await s.get(Conversation, to)
            if cand is not None and cand.kind == "agent" and cand.parent_id == ctx.conversation_id:
                target = cand
        if target is None:
            raise ToolError("you can only message your parent or your own agents")
        target_id, target_is_agent = target.id, target.kind == "agent"
    from ..agent import MANAGER
    async with MANAGER.locks[target_id]:
        pair = tuple(sorted((ctx.conversation_id, target_id)))
        if MANAGER.pair_messages.get(pair, 0) >= 10:
            raise ToolError("message limit reached: at most 10 messages between the same pair without another tool call")
        if kind == "question" and MANAGER.active(target_id) is not None:
            question_id = uid()
            MANAGER.pair_messages[pair] = MANAGER.pair_messages.get(pair, 0) + 1
            task = asyncio.create_task(side.answer(target_id, ctx.conversation_id, question_id, text, ctx.tz))
            _SIDE_TASKS.add(task)
            task.add_done_callback(_SIDE_TASKS.discard)
            return f"message sent (id={question_id})"
        previous = None
        if target_is_agent and MANAGER.active(target_id) is None:
            async with SessionLocal() as s:
                c = await s.get(Conversation, target_id)
                previous = c.agent_status if c is not None else None
                if previous != "running":  # reviving a finished agent takes a slot again
                    _check_slots(await _tree_agents(s, c.root_id or ""))
        msg = await mailbox.post(target_id, text, from_id=ctx.conversation_id, kind=kind, reply_to=reply_to)
        MANAGER.pair_messages[pair] = MANAGER.pair_messages.get(pair, 0) + 1
        if MANAGER.active(target_id) is None:
            if target_is_agent:
                await _set_status(target_id, "running")
            try:
                await runtime.start_run(target_id, text, add_user=False, headless=target_is_agent, tz=ctx.tz)
            except Exception as e:  # noqa: BLE001
                if target_is_agent:
                    await _set_status(target_id, previous or "failed")
                raise ToolError(f"the message was queued but the recipient could not start: {e}") from e
    return f"message sent (id={msg.id})"


async def stop_tree(agent_id: str) -> int:
    """Stop an agent and everything below it. Agents that already finished keep their outcome."""
    from ..agent import MANAGER
    async with SessionLocal() as s:
        ids = [agent_id]
        frontier = [agent_id]
        while frontier:
            kids = (await s.execute(select(Conversation).where(Conversation.parent_id.in_(frontier)))).scalars().all()
            frontier = [k.id for k in kids if k.id not in ids]
            ids.extend(frontier)
        rows = (await s.execute(select(Conversation).where(Conversation.id.in_(ids), Conversation.agent_status == "running"))).scalars().all()
        for c in rows:
            c.agent_status = "cancelled"
        stopped = len(rows)
        await s.commit()
    for cid in ids:
        run = MANAGER.active(cid)
        if run:
            run.cancel.set()
    return stopped


async def stop_agent(a, ctx: ToolContext):
    agent_id = str(a.get("agent_id") or "")
    async with SessionLocal() as s:
        child = await s.get(Conversation, agent_id)
        if not child or child.kind != "agent" or child.parent_id != ctx.conversation_id:
            raise ToolError("only a direct child agent can be stopped")
    stopped = await stop_tree(agent_id)
    from ..agent import _maybe_finish_waiting_parent
    await _maybe_finish_waiting_parent(ctx.conversation_id, tz=ctx.tz)
    return f"stopped {stopped} agent(s)"
