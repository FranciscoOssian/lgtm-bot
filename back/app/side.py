"""Side questions (phase 4): answer a question about a busy agent with a tool-less model call over its transcript.
The target's history and run are untouched; the answer is posted to the asker as info with reply_to."""
import json
import logging
import time

from sqlalchemy import select

from . import mailbox, runtime
from .core import record_usage, route_model, spec_for
from .db import SessionLocal
from .models import Conversation, Message
from .providers import complete_text

log = logging.getLogger(__name__)
SYSTEM = ("Answer the question about this agent using only the transcript. Be short. You cannot act. "
          "If the transcript does not answer it, reply with NOT_KNOWN.")
TRANSCRIPT_CHARS = 40_000
ARGS_CHARS = 500
RESULT_CHARS = 1500


def transcript(msgs: list[Message]) -> str:
    lines = []
    for m in msgs:
        if m.text:
            lines.append(f"{m.role.upper()}: {m.text}")
        for c in m.tool_calls or []:
            args = json.dumps(c.get("args") or {}, ensure_ascii=False)[:ARGS_CHARS]
            result = c.get("result")
            res = "STILL RUNNING" if result is None else str(result)[:RESULT_CHARS]
            lines.append(f"TOOL {c.get('name')}: {args} -> {res}")
    return "\n".join(lines)[-TRANSCRIPT_CHARS:]


async def _post_answer(asker_id: str, target_id: str, question_id: str, text: str, tz: str | None) -> None:
    """Post the answer and, when the asker already ended its run, start one so the answer is not left unread."""
    from .agent import MANAGER  # lazy: agent -> tools -> side
    async with MANAGER.locks[asker_id]:
        await mailbox.post(asker_id, text, from_id=target_id, kind="info", reply_to=question_id)
        if MANAGER.active(asker_id) is not None:
            return
        async with SessionLocal() as s:
            asker = await s.get(Conversation, asker_id)
        if asker is None or (asker.kind == "agent" and asker.agent_status != "running"):
            return  # a finished agent has already reported
        try:
            await runtime.start_run(asker_id, text, add_user=False, headless=asker.kind == "agent", tz=tz)
        except Exception:  # noqa: BLE001 - the answer is queued either way; the next run of the chat reads it
            log.warning("could not wake %s with a side answer", asker_id, exc_info=True)


async def answer(target_id: str, asker_id: str, question_id: str, text: str, tz: str | None = None) -> None:
    """Answer `text` about the target from its DB transcript and post the answer to the asker as info."""
    try:
        async with SessionLocal() as s:
            msgs = (await s.execute(select(Message).where(Message.conversation_id == target_id).order_by(Message.seq))).scalars().all()
            conv = await s.get(Conversation, target_id)
            mid = (await route_model(s, conv, text, None))[0] if conv is not None else None
            resolved = await spec_for(s, mid) if mid else None
        if not resolved:
            raise RuntimeError("no model configured")
        mc, prov, spec = resolved
        prompt = f"Question: {text}\n\nTranscript:\n{transcript(msgs)}"
        t0 = time.time()
        out, usage = await complete_text(spec, SYSTEM, prompt)
        await record_usage(mc, prov, "side_question", usage, int((time.time() - t0) * 1000), target_id)
        reply = out.strip()
        if reply == "NOT_KNOWN":
            from .agent import MANAGER
            if MANAGER.active(target_id) is not None:  # if it just finished, its report answers instead
                await mailbox.post(target_id, text, from_id=asker_id, kind="question")
            await _post_answer(asker_id, target_id, question_id, "not known yet", tz)
        else:
            await _post_answer(asker_id, target_id, question_id, reply, tz)
    except Exception as e:  # noqa: BLE001 - a side question must never crash a run
        try:
            await _post_answer(asker_id, target_id, question_id, f"could not answer: {type(e).__name__}", tz)
        except Exception:  # noqa: BLE001
            pass
