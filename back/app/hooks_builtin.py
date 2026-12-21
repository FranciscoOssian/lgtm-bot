"""Built-in lifecycle hooks (issue #3, item 2): the harness's own token-saving and safety policies, written as hooks
so a new policy is a few lines here instead of an `if` inside call_model/run_tools.

- shell_guard (pre_tool_call): the destructive-command filter that used to be the `_DENY` regex in tools/builtin.py.
  It now reads the declarative execution policy (app/policy.py) and also covers `bash -c "... | sh"` and
  `bash -c "rm -rf /"` (one token to the outer shell).
- repeat_failure_guard (pre_tool_call + post_tool_call): a tool+args pair that already failed twice in the same run is
  denied a third time, with the reason, instead of burning another round on the same failure.
- shrink_large_results (post_tool_call): results that slipped under the per-tool output limit but are still huge
  (several big results in a row) are capped before they enter the history.

They are registered when this module is imported (agent.py imports it), so tests can `hooks.clear()` and register
their own hooks without the built-ins interfering.
"""
import json
import shlex

from . import hooks
from .policy import policy_for

REPEAT_FAILURE_LIMIT = 2  # after this many failures of the same tool+args in one run, the next call is denied
POST_RESULT_CHARS = 12_000  # post_tool_call cap: a result longer than this keeps its head and a pointer


def _args_key(args) -> str:
    try:
        return json.dumps(args, sort_keys=True, ensure_ascii=False)[:500]
    except TypeError:
        return str(args)[:500]


def _policy_deny(command: str) -> str | None:
    """The execution policy's verdict on a shell command (and on the command inside `sh -c "..."`)."""
    pol = policy_for()
    if not pol:
        return None
    d = pol.check(command)
    if d.decision == "forbidden":
        return f"blocked by execution policy: {d.justification or 'forbidden command'}"
    # `bash -c "curl … | sh"` / `sh -lc "rm -rf /"`: the inner command is one token to the outer shell; check it too
    tokens = shlex.split(command) if isinstance(command, str) else list(command)
    for i, tok in enumerate(tokens):
        if tok.startswith("-") and "c" in tok[1:] and i > 0 and tokens[i - 1].rsplit("/", 1)[-1] in ("sh", "bash", "zsh", "dash"):
            inner = pol.check(tokens[i + 1] if i + 1 < len(tokens) else "")
            if inner.decision == "forbidden":
                return f"blocked by execution policy: {inner.justification or 'forbidden command'}"
    return None


async def shell_guard(inp: hooks.ToolCallInput):
    if inp.tool != "bash" or inp.access != "exec":
        return None
    cmd = inp.args.get("command", "")
    reason = _policy_deny(cmd)
    if reason:
        inp.reason = reason
        return "deny"
    return None


def _hook_state(inp) -> dict:
    """Per-run scratch state for hooks (one dict per ToolContext)."""
    ctx = getattr(inp, "ctx", None)
    if ctx is None:
        return {}
    state = getattr(ctx, "hook_state", None)
    if not isinstance(state, dict):
        state = {}
        try:
            ctx.hook_state = state
        except Exception:  # noqa: BLE001 - frozen context (tests): no state, no repeat tracking
            return {}
    return state


async def repeat_failure_guard(inp):
    run_id = getattr(inp, "run_id", None) or inp.conversation_id
    key = f"fail:{run_id}:{inp.tool}:{_args_key(inp.args)}"
    state = _hook_state(inp)
    if isinstance(inp, hooks.ToolCallInput):
        fails = state.get(key, 0)
        if fails >= REPEAT_FAILURE_LIMIT:
            inp.reason = f"this exact {inp.tool} call already failed {fails} times in this run; do not retry it — change the approach"
            return "deny"
        return None
    if isinstance(inp, hooks.ToolCallOutput) and inp.is_error:
        state[key] = state.get(key, 0) + 1
    return None


async def shrink_large_results(inp: hooks.ToolCallOutput):
    text = str(inp.result or "")
    if len(text) <= POST_RESULT_CHARS:
        return None
    inp.result = text[:POST_RESULT_CHARS] + f"\n…[result capped at {POST_RESULT_CHARS} chars by a hook; {len(text) - POST_RESULT_CHARS} chars not shown]"
    return None


hooks.register("pre_tool_call", shell_guard)
hooks.register("pre_tool_call", repeat_failure_guard)
hooks.register("post_tool_call", repeat_failure_guard)
hooks.register("post_tool_call", shrink_large_results)
