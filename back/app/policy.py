"""Declarative execution policy (issue #3, item 3) — the Codex `execpolicy` idea, in a tiny Python-subset DSL.

A policy file is a Starlark-looking list of rules:

    prefix_rule(
        pattern=["rm", "-rf", "/"],
        decision="forbidden",
        justification="deleting the filesystem root",
        match=[["rm", "-rf", "/"], ["sudo", "rm", "-rf", "/"]],
        not_match=[["rm", "-rf", "./build"]],
    )
    prefix_rule(pattern=["git", "status"], decision="allow", justification="read-only git status")

Semantics (Codex execpolicy):
- `pattern` is a token prefix of the command; tokens are matched exactly after `shlex` splitting.
- `match` / `not_match` are token lists (strings are split with shlex, lists are used as-is). They are validated at load:
  the rule is only accepted if every `match` example matches it and no `not_match` example does. A bad example is a
  load error naming the rule, not a silent pass.
- The most severe decision wins: forbidden > prompt > allow.
- Every decision carries the matched rule's `justification` (if any) and the rule index, so the CLI and the approval
  UI can say *why*.

CLI (no agent, no DB):

    python -m app.policy check --rules back/policy/execpolicy.py git status
    python -m app.policy check --rules back/policy/execpolicy.py --json "rm -rf /"
    python -m app.policy lint --rules back/policy/execpolicy.py

`check` prints JSON: {"command": [...], "decision": "forbidden|prompt|allow|none", "justification": "...", "rule": i}.
`none` means no rule matched and the caller falls back to the category rules.
"""
from __future__ import annotations

import argparse
import ast
import json
import shlex
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DECISIONS = ("allow", "prompt", "forbidden")
SEVERITY = {"allow": 0, "prompt": 1, "forbidden": 2}
# what the harness understands: allow | ask | deny
HARNESS = {"allow": "allow", "prompt": "ask", "forbidden": "deny"}
DEFAULT_POLICY_FILE = Path(__file__).resolve().parent / "policy" / "execpolicy.py"


class PolicyError(ValueError):
    """The policy file is invalid (syntax, unknown keyword, bad decision, failing match/not_match example)."""


@dataclass
class Rule:
    pattern: list[str]
    decision: str
    justification: str = ""
    match: list[list[str]] = field(default_factory=list)
    not_match: list[list[str]] = field(default_factory=list)
    index: int = 0
    name: str | None = None

    def matches(self, tokens: list[str]) -> bool:
        return len(tokens) >= len(self.pattern) and tokens[: len(self.pattern)] == self.pattern

    def to_dict(self) -> dict:
        return {"index": self.index, "pattern": self.pattern, "decision": self.decision, "justification": self.justification,
                "match": self.match, "not_match": self.not_match, **({"name": self.name} if self.name else {})}


@dataclass
class Decision:
    decision: str  # allow | prompt | forbidden | none
    justification: str = ""
    rule: int | None = None
    pattern: list[str] | None = None
    rules: list[int] = field(default_factory=list)  # every rule that matched

    @property
    def harness(self) -> str | None:
        """allow | ask | deny, or None when no rule matched."""
        return HARNESS.get(self.decision)

    def to_dict(self, tokens: list[str] | None = None) -> dict:
        out: dict[str, Any] = {"decision": self.decision, "justification": self.justification, "rule": self.rule}
        if self.pattern is not None:
            out["pattern"] = self.pattern
        if tokens is not None:
            out["command"] = tokens
        if self.rules:
            out["matched_rules"] = self.rules
        return out


# ------------------------------------------------------------------ tokenizing
def split_command(command: str | list[str] | tuple[str, ...]) -> list[str]:
    """Shell command -> argv tokens. A string is split with shlex; unbalanced quotes fall back to a plain split
    (a rule must still be able to judge a malformed command)."""
    if isinstance(command, (list, tuple)):
        return [str(t) for t in command]
    command = str(command)
    try:
        return shlex.split(command, posix=True)
    except ValueError:
        return command.split()


def _example_tokens(example: Any) -> list[str]:
    if isinstance(example, str):
        return split_command(example)
    if isinstance(example, (list, tuple)) and all(isinstance(t, str) for t in example):
        return list(example)
    raise PolicyError(f"match/not_match examples must be strings or lists of strings, got {example!r}")


# ------------------------------------------------------------------ loading / validating
_RULE_KW = {"pattern", "decision", "justification", "match", "not_match", "name"}


def _eval_rule_call(call: ast.Call, index: int) -> Rule:
    if not (isinstance(call.func, ast.Name) and call.func.id == "prefix_rule"):
        raise PolicyError(f"rule #{index + 1}: only prefix_rule(...) calls are allowed, got {ast.unparse(call.func)}")
    if call.args:
        raise PolicyError(f"rule #{index + 1}: prefix_rule takes keyword arguments only (pattern=..., decision=..., ...)")
    kw: dict[str, Any] = {}
    for k in call.keywords:
        if k.arg is None or k.arg not in _RULE_KW:
            raise PolicyError(f"rule #{index + 1}: unknown keyword {k.arg!r}; allowed: {', '.join(sorted(_RULE_KW))}")
        if k.arg in kw:
            raise PolicyError(f"rule #{index + 1}: duplicate keyword {k.arg!r}")
        try:
            kw[k.arg] = ast.literal_eval(k.value)
        except (ValueError, SyntaxError):
            raise PolicyError(f"rule #{index + 1}: {k.arg} must be a literal (string, list of strings, ...)")
    pattern = kw.get("pattern")
    if not isinstance(pattern, list) or not pattern or not all(isinstance(t, str) and t for t in pattern):
        raise PolicyError(f"rule #{index + 1}: pattern must be a non-empty list of non-empty strings")
    decision = kw.get("decision")
    if decision not in DECISIONS:
        raise PolicyError(f"rule #{index + 1}: decision must be one of {', '.join(DECISIONS)}, got {decision!r}")
    justification = kw.get("justification", "")
    if not isinstance(justification, str):
        raise PolicyError(f"rule #{index + 1}: justification must be a string")
    match = [_example_tokens(e) for e in kw.get("match", [])]
    not_match = [_example_tokens(e) for e in kw.get("not_match", [])]
    name = kw.get("name")
    if name is not None and not isinstance(name, str):
        raise PolicyError(f"rule #{index + 1}: name must be a string")
    rule = Rule(list(pattern), decision, justification, match, not_match, index, name)
    # validate the examples against the rule itself: a rule that contradicts its own examples is a bug, not a pass
    for ex in rule.match:
        if not rule.matches(ex):
            raise PolicyError(f"rule #{index + 1} ({rule.pattern}): match example {ex} does not match the pattern")
    for ex in rule.not_match:
        if rule.matches(ex):
            raise PolicyError(f"rule #{index + 1} ({rule.pattern}): not_match example {ex} matches the pattern")
    return rule


def parse_policy(source: str, origin: str = "<policy>") -> list[Rule]:
    """Parse policy source text into validated rules. Raises PolicyError with the rule index and reason."""
    try:
        tree = ast.parse(source, filename=origin, mode="exec")
    except SyntaxError as e:
        raise PolicyError(f"{origin}:{e.lineno}: syntax error: {e.msg}")
    rules: list[Rule] = []
    for node in tree.body:
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            continue  # docstring
        if not isinstance(node, ast.Expr) or not isinstance(node.value, ast.Call):
            raise PolicyError(f"{origin}:{getattr(node, 'lineno', '?')}: expected prefix_rule(...) calls (or comments), got {type(node).__name__}")
        try:
            rules.append(_eval_rule_call(node.value, len(rules)))
        except PolicyError as e:
            raise PolicyError(f"{origin}: {e}")
    return rules


def load_policy(path: str | Path) -> list[Rule]:
    p = Path(path)
    if not p.is_file():
        raise PolicyError(f"policy file not found: {p}")
    return parse_policy(p.read_text("utf-8"), str(p))


# ------------------------------------------------------------------ evaluation
class Policy:
    """A compiled policy: an ordered list of rules plus the lookup. Immutable after construction."""

    def __init__(self, rules: list[Rule] | None = None):
        self.rules: list[Rule] = list(rules or [])

    @classmethod
    def from_file(cls, path: str | Path) -> "Policy":
        return cls(load_policy(path))

    def __bool__(self) -> bool:
        return bool(self.rules)

    def check(self, command: str | list[str] | tuple[str, ...]) -> Decision:
        """Evaluate a command (string or argv). The most severe matching rule wins; ties keep the first rule."""
        tokens = split_command(command)
        hits = [r for r in self.rules if r.matches(tokens)]
        if not hits:
            return Decision("none")
        best = max(hits, key=lambda r: (SEVERITY[r.decision], -r.index))
        return Decision(best.decision, best.justification, best.index, list(best.pattern), [r.index for r in hits])


def default_policy_path() -> Path:
    return DEFAULT_POLICY_FILE


_CACHE: dict[str, tuple[float, Policy]] = {}
_ACTIVE: str | None = None  # configured by start_run from the agent settings (AgentConfig.policy_file)


def set_active_policy(path: str | None) -> None:
    """Point every decide()/hook at the configured policy file (None = the bundled default)."""
    global _ACTIVE
    _ACTIVE = (path or "").strip() or None


def active_policy_path() -> Path:
    return Path(_ACTIVE) if _ACTIVE else DEFAULT_POLICY_FILE


def policy_for(path: str | Path | None = None) -> Policy:
    """The policy in effect for a run: the configured file when it exists (reloaded when its mtime changes),
    otherwise the bundled default (`app/policy/execpolicy.py`). A broken file raises PolicyError."""
    p = Path(path) if path else active_policy_path()
    if not p.is_file():
        if path:
            raise PolicyError(f"policy file not found: {p}")
        return Policy()
    mtime = p.stat().st_mtime
    key = str(p)
    cached = _CACHE.get(key)
    if cached and cached[0] == mtime:
        return cached[1]
    pol = Policy(load_policy(p))
    _CACHE[key] = (mtime, pol)
    return pol


def check_command(command: str | list[str], path: str | Path | None = None) -> Decision:
    return policy_for(path).check(command)


# ------------------------------------------------------------------ CLI
def _cli(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m app.policy", description="Declarative execution policy for the agent's shell tool.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="evaluate a command against the rules and print the decision as JSON")
    c.add_argument("--rules", default=str(DEFAULT_POLICY_FILE), help=f"policy file (default: {DEFAULT_POLICY_FILE})")
    c.add_argument("--json", action="store_true", help="accepted for symmetry: the output is always JSON")
    c.add_argument("command", nargs=argparse.REMAINDER, help="the command, e.g. git status  (use -- before it when it starts with -)")
    lnt = sub.add_parser("lint", help="load the rules and print them (fails on an invalid rule or example)")
    lnt.add_argument("--rules", default=str(DEFAULT_POLICY_FILE))
    args = ap.parse_args(argv)

    try:
        if args.cmd == "lint":
            rules = load_policy(args.rules)
            print(json.dumps({"ok": True, "rules": [r.to_dict() for r in rules]}, ensure_ascii=False))
            return 0
        cmd = list(args.command)
        if cmd and cmd[0] == "--":
            cmd = cmd[1:]
        if not cmd:
            ap.error("check needs a command")
        pol = Policy.from_file(args.rules)
        tokens = split_command(cmd[0]) if len(cmd) == 1 else cmd
        d = pol.check(tokens)
        print(json.dumps(d.to_dict(tokens), ensure_ascii=False))
        return 0
    except PolicyError as e:
        print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":  # pragma: no cover - exercised through subprocess in tests
    raise SystemExit(_cli())
