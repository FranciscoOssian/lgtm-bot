import json
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import mailbox
from ..agent import MANAGER, start_run
from ..core import main_conversation_id
from ..db import SessionLocal, get_session
from ..models import AgentMessage, Conversation, Message
from ..schemas import ConversationDetail, ConversationOut, MainThread, Ok, RunStarted
from ..workspace import get_scoped, scoped

r = APIRouter()


def conv_out(c: Conversation) -> dict:
    return {"id": c.id, "title": c.title, "pinned": c.pinned, "model_config_id": c.model_config_id,
            "updated_at": c.updated_at.isoformat(), "kind": c.kind, "todos": c.todos}


def msg_out(m: Message) -> dict | None:
    if m.role == "agent_message":
        return None
    return {"id": m.id, "role": m.role, "text": m.text, "reasoning": m.reasoning, "tool_calls": m.tool_calls, "attachments": [{"name": a.get("name")} for a in m.attachments or []],
            "usage": m.usage, "model": m.model_label, "created_at": m.created_at.isoformat()}


class ConvIn(BaseModel):
    title: str | None = Field(None, max_length=200)
    purpose: Literal["task"] | None = Field(None, description="'task' creates a throw-away draft chat that can only create/edit tasks")
    model_config_id: str | None = None
    pinned: bool | None = None


class Attachment(BaseModel):
    name: str = Field(max_length=200)
    content: str = Field(max_length=120_000)


class MsgIn(BaseModel):
    text: str = Field(max_length=100_000)
    attachments: list[Attachment] = []
    tz: str | None = Field(None, max_length=60)
    mode: Literal["chat", "call"] = Field("chat", description="call = the user is on a voice call: short spoken replies, and the agent may end the call (only after the user agrees)")


@r.get("/conversations", response_model=list[ConversationOut], summary="List channels (not the main thread)")
async def list_conversations(s: AsyncSession = Depends(get_session)):
    rows = (await s.execute(select(Conversation).where(scoped(Conversation), Conversation.kind == "chat").order_by(Conversation.pinned.desc(), Conversation.updated_at.desc()).limit(200))).scalars().all()
    return [conv_out(c) for c in rows]


@r.post("/conversations", response_model=ConversationOut, summary="Create a channel")
async def create_conversation(body: ConvIn, s: AsyncSession = Depends(get_session)):
    if body.purpose == "task":
        # drafts are throw-away; the client deletes on close, and stale ones (closed tab, crash) are swept here
        old = datetime.now(timezone.utc) - timedelta(hours=6)
        for d in (await s.execute(select(Conversation).where(Conversation.kind == "draft", Conversation.updated_at < old))).scalars().all():
            if not MANAGER.active(d.id):
                await s.delete(d)
    c = Conversation(title=body.title or ("Task draft" if body.purpose == "task" else "New chat"), model_config_id=body.model_config_id, kind="draft" if body.purpose == "task" else "chat")
    s.add(c)
    await s.commit()
    return conv_out(c)


@r.get("/conversations/{cid}", response_model=ConversationDetail)
async def get_conversation(cid: str, s: AsyncSession = Depends(get_session)):
    c = await get_scoped(s, Conversation, cid)
    if not c or c.kind == "agent":
        raise HTTPException(404)
    msgs = (await s.execute(select(Message).where(Message.conversation_id == cid).order_by(Message.seq))).scalars().all()
    pending = (await s.execute(select(AgentMessage).where(AgentMessage.to_id == cid, AgentMessage.from_id.is_(None),
                                                          AgentMessage.delivered_at.is_(None)).order_by(AgentMessage.seq))).scalars().all()
    run = MANAGER.active(cid)
    messages = [x for m in msgs if (x := msg_out(m)) is not None]
    messages += [{"id": a.id, "role": "user", "text": a.text, "reasoning": "", "tool_calls": [], "attachments": [{"name": x.get("name")} for x in a.attachments or []],
                  "usage": None, "model": None, "created_at": a.created_at.isoformat()} for a in pending]
    return {**conv_out(c), "summary": c.summary, "messages": messages, "active_run_id": run.id if run else None}


@r.patch("/conversations/{cid}", response_model=ConversationOut)
async def patch_conversation(cid: str, body: ConvIn, s: AsyncSession = Depends(get_session)):
    c = await get_scoped(s, Conversation, cid)
    if not c or c.kind == "agent":
        raise HTTPException(404)
    d = body.model_dump(exclude_unset=True)
    for k, v in d.items():
        setattr(c, k, v)
    await s.commit()
    return conv_out(c)


@r.delete("/conversations/{cid}", response_model=Ok)
async def delete_conversation(cid: str, s: AsyncSession = Depends(get_session)):
    if await s.get(Conversation, cid) and not await get_scoped(s, Conversation, cid):
        raise HTTPException(404)
    ids = [cid]
    frontier = [cid]
    while frontier:
        kids = (await s.execute(select(Conversation.id).where(Conversation.parent_id.in_(frontier)))).scalars().all()
        frontier = [k for k in kids if k not in ids]
        ids.extend(frontier)
    for x in ids:
        run = MANAGER.active(x)
        if run:
            run.cancel.set()
    await s.execute(delete(Conversation).where(Conversation.id.in_(ids)))
    await s.commit()
    return {"ok": True}


@r.post("/conversations/{cid}/messages", response_model=RunStarted, status_code=200, summary="Send a message; the run continues server-side")
async def send_message(cid: str, body: MsgIn):
    atts = [a.model_dump() for a in body.attachments]
    async with SessionLocal() as s:
        c = await get_scoped(s, Conversation, cid)
        if not c or c.kind == "agent":
            raise HTTPException(404)
    try:
        async with MANAGER.locks[cid]:
            run = MANAGER.active(cid)
            if run:
                await mailbox.post(cid, body.text, attachments=atts)
                return {"run_id": run.id}
            run = await start_run(cid, body.text, atts, tz=body.tz, call=body.mode == "call")
    except LookupError:
        raise HTTPException(404, "conversation not found")
    except RuntimeError as e:
        raise HTTPException(409, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"run_id": run.id}


@r.get("/main", response_model=MainThread)
async def main_thread(s: AsyncSession = Depends(get_session)):
    """The single continuous conversation with the agent (created on first use)."""
    return {"id": await main_conversation_id(s)}


@r.post("/conversations/{cid}/regenerate", response_model=RunStarted)
async def regenerate(cid: str, tz: str | None = None, s: AsyncSession = Depends(get_session)):
    if not await get_scoped(s, Conversation, cid):
        raise HTTPException(404)
    if MANAGER.active(cid):
        raise HTTPException(409, "a run is already active in this conversation")
    last = (await s.execute(select(Message).where(Message.conversation_id == cid, Message.role == "user").order_by(Message.seq.desc()).limit(1))).scalar_one_or_none()
    if not last:
        raise HTTPException(404, "nothing to regenerate")
    await s.execute(delete(Message).where(Message.conversation_id == cid, Message.seq > last.seq))
    await s.commit()
    try:
        run = await start_run(cid, last.text, tz=tz, add_user=False)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"run_id": run.id}


@r.get("/runs/{rid}/stream", summary="Replayable event stream of a run (SSE)", response_class=StreamingResponse,
       responses={200: {"description": "text/event-stream. Each `data:` line is one JSON object, schema `RunEvent` (discriminated by `type`). Resume with ?from=<last i + 1>. Comment lines (`: ka`) are keep-alives.",
                        "content": {"text/event-stream": {"schema": {"$ref": "#/components/schemas/RunEvent"}}}}})
async def stream_run(rid: str, start: int = Query(0, alias="from")):
    run = MANAGER.runs.get(rid)
    if not run:
        raise HTTPException(404, "run not found")

    async def gen():
        async for ev in run.stream(start):
            yield ": ka\n\n" if ev is None else f"id: {ev['i']}\ndata: {json.dumps(ev)}\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"})


@r.post("/runs/{rid}/cancel", response_model=Ok)
async def cancel_run(rid: str):
    run = MANAGER.runs.get(rid)
    if not run:
        raise HTTPException(404)
    run.cancel.set()
    return {"ok": True}


class Approval(BaseModel):
    decision: Literal["allow", "allow_session", "deny"]


@r.post("/runs/{rid}/approvals/{call_id}", response_model=Ok)
async def approve(rid: str, call_id: str, body: Approval):
    run = MANAGER.runs.get(rid)
    fut = run.approvals.get(call_id) if run else None
    if not fut or fut.done():
        # the run may already have settled this call itself (e.g. the execution policy denied it): not a crash
        raise HTTPException(409, "this approval is no longer pending")
    fut.set_result(body.decision)
    return {"ok": True}


class Answer(BaseModel):
    answer: str = Field(max_length=2000)


@r.post("/runs/{rid}/answers/{call_id}", response_model=Ok)
async def answer_question(rid: str, call_id: str, body: Answer):
    run = MANAGER.runs.get(rid)
    fut = run.approvals.get(call_id) if run else None
    if not fut or fut.done():
        raise HTTPException(409, "this question is no longer pending")
    fut.set_result(body.answer.strip() or "deny")
    return {"ok": True}
