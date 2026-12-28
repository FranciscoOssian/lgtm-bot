"""Read-only window on background agents, plus stopping one. The user never talks to an agent: only the orchestrator does."""
import json
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import mailbox, runtime
from ..agent import MANAGER, PENDING, _maybe_finish_waiting_parent
from ..db import SessionLocal, get_session
from ..models import AgentMessage, Conversation, Message, Usage
from ..schemas import AgentDetail, AgentOut, Ok
from ..tools.agents import stop_tree
from ..workspace import get_scoped, scoped

r = APIRouter()

LINGER_S = 30  # a finished agent stays listed this long, so the client can show how it ended before it leaves
MAX_STEPS = 100
STOPPED_BY_USER = "The user stopped this agent. Do not start it again unless they ask."


def _clip(args: dict | None) -> dict:
    return {k: (v[:200] if isinstance(v, str) else v if isinstance(v, (int, float, bool)) else json.dumps(v)[:200]) for k, v in (args or {}).items()}


def _shape_index(c: Conversation, by_id: dict[str, Conversation], siblings: dict[str, list[str]]) -> int:
    """Stable position used to pick a mascot: order among siblings, shifted for every level so a child differs from its parent."""
    own = siblings.get(c.parent_id or "", [c.id]).index(c.id)
    parent = by_id.get(c.parent_id or "")
    return own if parent is None else _shape_index(parent, by_id, siblings) + 2 + own


async def _tokens(s: AsyncSession, ids: list[str]) -> dict[str, int]:
    rows = (await s.execute(select(Usage.conversation_id, func.sum(Usage.input_tokens - Usage.cached_tokens + Usage.output_tokens))
                            .where(Usage.conversation_id.in_(ids)).group_by(Usage.conversation_id))).all()
    return {cid: int(n or 0) for cid, n in rows}


async def _describe(s: AsyncSession, shown: list[Conversation]) -> list[dict]:
    if not shown:
        return []
    roots = {c.root_id for c in shown}
    family = (await s.execute(select(Conversation).where(Conversation.kind == "agent", Conversation.root_id.in_(roots))
                              .order_by(Conversation.created_at, Conversation.id))).scalars().all()
    by_id = {c.id: c for c in family}
    siblings: dict[str, list[str]] = {}
    for c in family:
        siblings.setdefault(c.parent_id or "", []).append(c.id)
    ids = [c.id for c in shown]
    tokens = await _tokens(s, ids)
    last_ids = select(func.max(Message.seq)).where(Message.conversation_id.in_(ids), Message.role == "assistant",
                                                   func.json_array_length(Message.tool_calls) > 0).group_by(Message.conversation_id)
    last = {m.conversation_id: m for m in (await s.execute(select(Message).where(Message.seq.in_(last_ids)))).scalars().all()}
    told = dict((await s.execute(select(AgentMessage.to_id, func.max(AgentMessage.created_at))
                                 .join(Conversation, Conversation.id == AgentMessage.to_id)
                                 .where(AgentMessage.to_id.in_(ids), AgentMessage.from_id == Conversation.parent_id)
                                 .group_by(AgentMessage.to_id))).all())
    asked = dict((await s.execute(select(Usage.conversation_id, func.max(Usage.ts))
                                  .where(Usage.conversation_id.in_(ids), Usage.purpose == "side_question")
                                  .group_by(Usage.conversation_id))).all())
    waiting_runs = {p["run_id"] for p in PENDING.values()}
    out = []
    for c in shown:
        run = MANAGER.active(c.id)
        msg = last.get(c.id)
        call = next((x for x in reversed(msg.tool_calls) if x.get("result") is None), msg.tool_calls[-1]) if msg else None
        todos = c.todos or []
        running = c.agent_status == "running"
        out.append({
            "id": c.id, "root_id": c.root_id or "", "parent_id": c.parent_id or "", "depth": c.depth or 1, "title": c.title,
            "status": c.agent_status or "failed", "shape": _shape_index(c, by_id, siblings),
            "created_at": c.created_at.isoformat(), "finished_at": None if running else c.updated_at.isoformat(),
            "tool": {"name": call["name"], "args": _clip(call.get("args"))} if call else None,
            "todos_done": sum(1 for t in todos if t.get("status") == "completed"), "todos_total": len(todos),
            "tokens": tokens.get(c.id, 0), "needs_you": bool(run and run.id in waiting_runs), "idle": running and run is None,
            "told_at": told[c.id].isoformat() if c.id in told else None,
            "asked_at": asked[c.id].isoformat() if c.id in asked else None,
        })
    return out


@r.get("/agents", response_model=list[AgentOut], summary="Agents running now (and the ones that just finished)")
async def list_agents(s: AsyncSession = Depends(get_session)):
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=LINGER_S)
    q = select(Conversation).where(scoped(Conversation), Conversation.kind == "agent",
                                   (Conversation.agent_status == "running") | (Conversation.updated_at >= cutoff))
    shown = {c.id: c for c in (await s.execute(q)).scalars().all()}
    # keep the tree connected: a visible grandchild needs its parent listed even if that one finished long ago
    missing = {c.parent_id for c in shown.values() if c.depth and c.depth > 1 and c.parent_id not in shown}
    if missing:
        for c in (await s.execute(select(Conversation).where(Conversation.id.in_(missing), Conversation.kind == "agent"))).scalars().all():
            shown[c.id] = c
    return await _describe(s, sorted(shown.values(), key=lambda c: (c.created_at, c.id)))


async def _agent(s: AsyncSession, agent_id: str) -> Conversation:
    c = await get_scoped(s, Conversation, agent_id)
    if not c or c.kind != "agent":
        raise HTTPException(404)
    return c


@r.get("/agents/{agent_id}", response_model=AgentDetail, summary="What one agent was asked and what it has done (read only)")
async def get_agent(agent_id: str, s: AsyncSession = Depends(get_session)):
    c = await _agent(s, agent_id)
    [base] = await _describe(s, [c])
    msgs = (await s.execute(select(Message).where(Message.conversation_id == agent_id).order_by(Message.seq))).scalars().all()
    goal, steps = "", []
    for m in msgs:
        if m.role == "user" and not goal:
            goal = m.text.removeprefix("TASK:\n").split("\n\nCONTEXT:\n")[0].strip()
        elif m.role == "agent_message":
            body = m.text.partition(">")[2].removesuffix("</agent_message>")
            steps.append({"id": m.id, "kind": "message", "text": body[:300], "name": None, "args": {}, "state": "ok"})
        elif m.role == "assistant":
            for call in m.tool_calls or []:
                state = "run" if call.get("result") is None else "err" if call.get("is_error") else "ok"
                steps.append({"id": call["id"], "kind": "tool", "text": "", "name": call["name"], "args": _clip(call.get("args")), "state": state})
            if m.text and not m.tool_calls:
                steps.append({"id": m.id, "kind": "report", "text": m.text[:1000], "name": None, "args": {}, "state": "ok"})
    return {**base, "goal": goal[:1000], "steps": steps[-MAX_STEPS:]}


@r.post("/agents/{agent_id}/stop", response_model=Ok, summary="Stop an agent and the agents it created")
async def stop(agent_id: str):
    async with SessionLocal() as s:
        c = await _agent(s, agent_id)
        parent_id, was_running = c.parent_id or "", c.agent_status == "running"
    if not was_running:
        raise HTTPException(409, "this agent already finished")
    await stop_tree(agent_id)
    # The orchestrator is waiting for a report that will never come: tell it.
    async with MANAGER.locks[parent_id]:
        async with SessionLocal() as s:
            parent = await s.get(Conversation, parent_id)
        if parent is not None and (parent.kind != "agent" or parent.agent_status == "running"):
            await mailbox.post(parent_id, STOPPED_BY_USER, from_id=agent_id)
            if MANAGER.active(parent_id) is None:
                try:
                    await runtime.start_run(parent_id, STOPPED_BY_USER, add_user=False, headless=parent.kind == "agent")
                except ValueError:
                    pass  # no model configured: the note stays queued for the next run
    await _maybe_finish_waiting_parent(parent_id)
    return {"ok": True}
