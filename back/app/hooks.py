"""Lifecycle hooks: the extension point around the agent loop (issue #3, item 2).

Hooks are plain async (or sync) callables registered for one of four kinds, modelled on the Claude Agent SDK's
PreCompactHookInput / PreToolUseHookInput:

- pre_tool_call(input)  -> None | "allow" | "ask" | "deny" | {"decision": ..., "reason": ...}; may rewrite input.args
- post_tool_call(input) -> None; may rewrite input.result / input.is_error (e.g. shrink a huge result)
- pre_compact(input)    -> None | "cancel" | {"cancel": True, "reason": ...}; may rewrite input.summary
- post_compact(input)   -> None; may rewrite input.summary (e.g. append "what was lost")

A hook that raises is logged and ignored: hooks are an extension point, never a single point of failure.
Every kind also gets the hook's own inputs back (input.tool, input.args, input.result, input.summary...) so policies
like "count tokens per tool", "deny a tool that already failed twice in this run" or "cut big results" are a few lines.
"""
import inspect
import logging
from dataclasses import dataclass, field
from typing import Any, Callable

log = logging.getLogger(__name__)

KINDS = ("pre_tool_call", "post_tool_call", "pre_compact", "post_compact")
_REGISTRY: dict[str, list[Callable]] = {k: [] for k in KINDS}


def register(kind: str, fn: Callable) -> Callable:
    """Register a hook for `kind`. Returns `fn` so it can be used as a decorator. Re-registering the same function is a no-op."""
    if kind not in _REGISTRY:
        raise ValueError(f"unknown hook kind '{kind}'. Expected one of: {', '.join(KINDS)}")
    if fn not in _REGISTRY[kind]:
        _REGISTRY[kind].append(fn)
    return fn


def unregister(kind: str, fn: Callable) -> None:
    if kind in _REGISTRY and fn in _REGISTRY[kind]:
        _REGISTRY[kind].remove(fn)


def registered(kind: str) -> list[Callable]:
    return list(_REGISTRY[kind])


def clear() -> None:
    """Drop every hook (tests)."""
    for k in KINDS:
        _REGISTRY[k].clear()


async def run_hooks(kind: str, inp: Any) -> Any:
    """Run every hook of `kind` in registration order against the same mutable input; returns the last non-None result.
    Hooks see mutations made by earlier hooks. Exceptions are logged and skipped."""
    last = None
    for fn in list(_REGISTRY[kind]):
        try:
            res = fn(inp)
            if inspect.isawaitable(res):
                res = await res
        except Exception:  # noqa: BLE001 - a broken hook must never break the run
            log.exception("hook %s failed (%s)", getattr(fn, "__name__", fn), kind)
            continue
        if res is not None:
            last = res
    return last


# ------------------------------------------------------------------ hook inputs
@dataclass
class ToolCallInput:
    """Given to pre_tool_call hooks before a tool runs. Mutate `args` to rewrite them; return 'deny' to block the call."""
    tool: str
    args: dict
    call_id: str
    conversation_id: str
    access: str = "read"
    source: str = "builtin"
    decision: str | None = None  # the autonomy verdict before hooks: allow | ask | deny
    run_id: str | None = None
    headless: bool = False
    ctx: Any = None  # ToolContext (workspace, emit, mcp_servers, ...)
    reason: str | None = None  # set by a hook that denies
    decision_override: str | None = None  # a hook may force allow/ask/deny (deny is the usual one)
    meta: dict = field(default_factory=dict)  # free-form, per call, shared with post_tool_call


@dataclass
class ToolCallOutput:
    """Given to post_tool_call hooks after a tool ran (or was refused). Mutate `result` / `is_error` to adjust what the model sees."""
    tool: str
    args: dict
    call_id: str
    conversation_id: str
    result: Any = ""
    is_error: bool = False
    duration_ms: int = 0
    access: str = "read"
    source: str = "builtin"
    decision: str | None = None
    run_id: str | None = None
    headless: bool = False
    ctx: Any = None
    meta: dict = field(default_factory=dict)


@dataclass
class CompactInput:
    """Given to pre_compact hooks before the history is replaced by a summary; mutate `summary` to adjust the text
    (pre: the model's summary; post: the final text that will be stored), or cancel with 'cancel' / {"cancel": True}."""
    conversation_id: str
    trigger: str  # "budget" (automatic checkpoint) | "prompt" (CONTEXT CHECKPOINT COMPACTION)
    head: list = field(default_factory=list)  # messages being folded into the summary
    tail: list = field(default_factory=list)  # messages kept verbatim after the checkpoint
    summary: str = ""
    aborted: bool = False
    reason: str | None = None
    tokens_before: int = 0
    tokens_after: int = 0
    ctx: Any = None
    meta: dict = field(default_factory=dict)


CompactOutput = CompactInput


def _as_decision(res: Any) -> tuple[str | None, str | None]:
    """Normalise a hook return value to (decision, reason). Accepts 'deny', {'decision': 'deny', 'reason': ...}, None."""
    if res is None:
        return None, None
    if isinstance(res, str):
        return (res if res in ("allow", "ask", "deny", "cancel") else None), None
    if isinstance(res, dict):
        d = res.get("decision") or ("deny" if res.get("deny") else "cancel" if res.get("cancel") else None)
        return (d if d in ("allow", "ask", "deny", "cancel") else None), res.get("reason")
    return None, None
