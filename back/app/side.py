"""Side questions (phase 4): answer a question about a busy agent with a tool-less model call over its transcript.
The target's history and run are untouched; the answer is posted to the asker as info with reply_to."""
import json
import time

from sqlalchemy import select

from . import mailbox
from .core import record_usage, route_model, spec_for
from .db import SessionLocal
from .models import Conversation, Message
from .providers import complete_text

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


async def answer(target_id: str, asker_id: str, question_id: str, text: str) -> None:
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
            await mailbox.post(asker_id, "not known yet", from_id=target_id, kind="info", reply_to=question_id)
            await mailbox.post(target_id, text, from_id=asker_id, kind="question")
        else:
            await mailbox.post(asker_id, reply, from_id=target_id, kind="info", reply_to=question_id)
    except Exception as e:  # noqa: BLE001 - a side question must never crash a run
        try:
            await mailbox.post(asker_id, f"could not answer: {type(e).__name__}", from_id=target_id, kind="info", reply_to=question_id)
        except Exception:  # noqa: BLE001
            pass
