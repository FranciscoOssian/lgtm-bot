"""Mailbox: messages queued for a conversation while a run is active, delivered between model rounds."""
from sqlalchemy import select

from .db import SessionLocal
from .models import AgentMessage, Conversation, Message, now


async def post(to_id: str, text: str, *, from_id: str | None = None, kind: str = "info", reply_to: str | None = None,
               attachments: list | None = None) -> AgentMessage:
    is_parent = False
    async with SessionLocal() as s:
        m = AgentMessage(to_id=to_id, from_id=from_id, kind=kind, reply_to=reply_to, text=text, attachments=attachments or [])
        s.add(m)
        await s.commit()
        if from_id is not None:
            target = await s.get(Conversation, to_id)
            is_parent = target is not None and target.parent_id == from_id
    if is_parent and kind == "info":  # only an info from the direct parent interrupts; a question never does
        from .agent import MANAGER
        run = MANAGER.active(to_id)
        if run is not None:
            run.urgent.set()
    return m


async def has_pending(conv_id: str) -> bool:
    async with SessionLocal() as s:
        row = (await s.execute(
            select(AgentMessage.id).where(AgentMessage.to_id == conv_id, AgentMessage.delivered_at.is_(None)).limit(1)
        )).scalar_one_or_none()
        return row is not None


async def deliver(conv_id: str, *, only_user: bool = False) -> list[dict]:
    from .agent import MANAGER, to_neutral  # lazy: agent imports this module
    run = MANAGER.active(conv_id)
    if run is not None:
        run.urgent.clear()
    async with SessionLocal() as s:
        q = select(AgentMessage).where(AgentMessage.to_id == conv_id, AgentMessage.delivered_at.is_(None))
        if only_user:
            q = q.where(AgentMessage.from_id.is_(None))
        rows = (await s.execute(q.order_by(AgentMessage.seq))).scalars().all()
        if not rows:
            return []
        out: list[Message] = []
        for row in rows:
            if row.from_id is None:
                m = Message(conversation_id=conv_id, role="user", text=row.text, attachments=row.attachments or [])
            else:
                sender = await s.get(Conversation, row.from_id)
                title = sender.title if sender else ""
                m = Message(conversation_id=conv_id, role="agent_message",
                            text=f'<agent_message from="{title}" kind="{row.kind}" id="{row.id}">{row.text}</agent_message>')
            row.delivered_at = now()
            s.add(m)
            out.append(m)
        await s.commit()
        return [to_neutral(m) for m in out]
