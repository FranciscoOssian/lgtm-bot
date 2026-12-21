"""Context compaction as a handoff checkpoint (issue #3, item 1).

When a run's history crosses the token budget, the harness does not let `load_history` drop old turns silently. It
replaces the history with a structured summary that becomes the new start of the context, prefixed with a fixed
handoff note telling the model it is continuing someone else's work (the Codex-style prefix), and triggered by the
literal prompt `CONTEXT CHECKPOINT COMPACTION`.

The summary is generated with the summarization role model (lossless map/reduce via memory.summarize_text), persisted
to `Conversation.summary` + `summary_upto_seq`, and shown in the volatile `<conversation_summary>` block. If
summarization fails or is cancelled by a pre_compact hook, the caller keeps the previous shrink path: nothing breaks.
"""
import json

from .core import role_model_id, spec_for
from .memory import summarize_text

TRIGGER_PROMPT = "CONTEXT CHECKPOINT COMPACTION"
HANDOFF_PREFIX = (
    "Another language model started to solve this problem and produced a summary of its thinking process. "
    "You also have access to the state of the tools that were used by that language model. "
    "Use this to build on the work that has already been done and avoid duplicating work. "
    "Here is the summary produced by the other language model, use the information in this summary to assist with the "
    "user's request:"
)
STRUCTURE = (
    "Write the summary under these headings, in this order, keeping every concrete detail:\n"
    "1. Progress so far — what has been done, what was tried, what failed and why.\n"
    "2. Decisions taken and why.\n"
    "3. Constraints and user preferences that still apply.\n"
    "4. What remains to be done.\n"
    "5. Critical data — ids, file paths, URLs, numbers, names, exact values.\n"
    "Be precise and terse; no small talk. Never drop a file path, id, URL or number."
)
COMPACT_PROMPT = (
    "You are compacting the context of an ongoing task so another model can continue it without the original messages. "
    + STRUCTURE
)


def est_tokens(m: dict) -> int:
    """Same estimate the harness uses for the history budget (4 chars per token + overhead)."""
    return (len(m.get("text", "")) + len(json.dumps(m.get("tool_calls", []))) + len(m.get("reasoning", "")) * 0) // 4 + 4


def history_tokens(hist: list[dict]) -> int:
    return sum(est_tokens(m) for m in hist)


def split_history(hist: list[dict], budget: int) -> tuple[list[dict], list[dict]]:
    """(head, tail): fold the oldest messages until the rest fits ~half the budget; `tail` starts at a user message.
    head = the messages being folded into the summary, tail = kept verbatim after the checkpoint."""
    keep, acc = [], 0
    for m in reversed(hist):
        acc += est_tokens(m)
        keep.append(m)
        if acc >= budget // 2:
            break
    keep.reverse()
    # the kept part must start with a user message (an assistant/tool turn cannot stand alone after the checkpoint)
    while keep and keep[0].get("role") != "user":
        keep.pop(0)
    if not keep or len(keep) >= len(hist):
        # nothing left to keep, or everything would be folded: keep the newest user turn when possible
        idx = next((i for i in range(len(hist) - 1, -1, -1) if hist[i].get("role") == "user"), None)
        if idx is None or idx == 0:
            return hist, []
        keep = hist[idx:]
    cut = len(hist) - len(keep)
    return hist[:cut], hist[cut:]


def _to_message_like(d: dict):
    """Neutral history dict -> the Message-like shape memory.summarize_text expects (text, role, tool_calls)."""
    return type("M", (), {"text": d.get("text", ""), "role": d.get("role", "user"), "tool_calls": d.get("tool_calls") or []})()


def handoff_text(summary: str) -> str:
    """The fixed handoff prefix followed by the structured summary: the new start of the context."""
    body = summary.strip() or "(empty summary)"
    return f"{HANDOFF_PREFIX}\n\n{body}"


async def generate_summary(s, conv_id: str, conv, head: list[dict], existing: str, reason: str) -> tuple[str | None, str | None]:
    """Summarize `head` (+ the previous summary) with the summarization role model.
    Returns (summary, error). summary is None when no summarization model is configured or the call failed."""
    mid = await role_model_id(s, "summarization") if s is not None else None
    resolved = await spec_for(s, mid) if mid and s is not None else None
    if not resolved:
        return None, "no summarization model configured"
    mc, prov, spec = resolved
    msgs = [_to_message_like(d) for d in head]
    prev_conv = type("C", (), {"id": conv_id, "summary": existing or ""})()
    try:
        summary, _, _calls = await summarize_text(s, mc, prov, spec, prev_conv, msgs, system=COMPACT_PROMPT)
    except Exception as e:  # provider down, bad output: fall back to the shrink path
        return None, f"{type(e).__name__}: {str(e)[:200]}"
    if not summary or not summary.strip():
        return None, "empty summary"
    return summary.strip(), None
