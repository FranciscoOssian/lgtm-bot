"""Declarative execution policy (issue #3, item 3): parse/validate, severity precedence, match/not_match examples, CLI (no DB)."""
import asyncio
import json
import subprocess
import sys

import pytest

from app import agent, hooks, policy
from app.policy import Policy, PolicyError, parse_policy


def test_bundled_policy_loads_and_is_valid():
    pol = Policy.from_file(policy.default_policy_path())
    assert pol.rules, "the bundled policy must have rules"
    assert pol.check("git status").decision == "allow"
    assert pol.check("git status --short").decision == "allow"
    assert pol.check("rm -rf /").decision == "forbidden"
    assert pol.check("rm -rf /").justification == "deleting the filesystem root"
    assert pol.check("rm -rf ./build").decision == "none"  # a normal relative delete is not forbidden by the policy
    assert pol.check("echo hi").decision == "none"


def test_prefix_matching_is_token_exact():
    pol = Policy(parse_policy('prefix_rule(pattern=["git", "status"], decision="allow", match=[["git", "status"]])'))
    assert pol.check("git status").decision == "allow"
    assert pol.check("git status -s").decision == "allow"
    assert pol.check("git statuses").decision == "none", "a longer token is not a prefix match"
    assert pol.check("git").decision == "none"
    assert pol.check(["git", "status"]).decision == "allow"


def test_most_severe_decision_wins():
    pol = Policy(parse_policy('''
prefix_rule(pattern=["rm"], decision="allow")
prefix_rule(pattern=["rm", "-rf"], decision="prompt")
prefix_rule(pattern=["rm", "-rf", "/"], decision="forbidden")
'''))
    assert pol.check("rm x").decision == "allow"
    assert pol.check("rm -rf x").decision == "prompt"
    d = pol.check("rm -rf /")
    assert d.decision == "forbidden" and d.rule == 2 and set(d.rules) == {0, 1, 2}
    # prompt beats allow even when the allow rule comes later in the file
    pol2 = Policy(parse_policy('''
prefix_rule(pattern=["git", "push"], decision="prompt")
prefix_rule(pattern=["git"], decision="allow")
'''))
    assert pol2.check("git push origin").decision == "prompt"


def test_match_and_not_match_examples_are_validated_at_load():
    good = parse_policy('''
prefix_rule(
    pattern=["git", "status"],
    decision="allow",
    justification="read-only",
    match=["git status", ["git", "status", "-s"]],
    not_match=[["git", "commit"]],
)
''')
    assert good[0].justification == "read-only" and good[0].match == [["git", "status"], ["git", "status", "-s"]]
    with pytest.raises(PolicyError, match="match example"):
        parse_policy('prefix_rule(pattern=["git", "status"], decision="allow", match=[["git", "commit"]])')
    with pytest.raises(PolicyError, match="not_match example"):
        parse_policy('prefix_rule(pattern=["git", "status"], decision="allow", not_match=[["git", "status", "-s"]])')
    with pytest.raises(PolicyError, match="decision"):
        parse_policy('prefix_rule(pattern=["ls"], decision="maybe")')
    with pytest.raises(PolicyError, match="pattern"):
        parse_policy('prefix_rule(pattern=[], decision="allow")')
    with pytest.raises(PolicyError, match="keyword"):
        parse_policy('prefix_rule(pattern=["ls"], decision="allow", wat=True)')
    with pytest.raises(PolicyError, match="prefix_rule"):
        parse_policy('x = 1')


def test_policy_file_missing_is_an_error():
    with pytest.raises(PolicyError, match="not found"):
        policy.load_policy("/nonexistent/policy.py")


def test_cli_check_prints_json():
    r = subprocess.run([sys.executable, "-m", "app.policy", "check", "--rules", str(policy.default_policy_path()), "git", "status"],
                       cwd=policy.default_policy_path().parents[2], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout)
    assert out["decision"] == "allow" and out["command"] == ["git", "status"] and out["justification"] == "read-only git status"
    r = subprocess.run([sys.executable, "-m", "app.policy", "check", "--rules", str(policy.default_policy_path()), "rm", "-rf", "/"],
                       cwd=policy.default_policy_path().parents[2], capture_output=True, text=True)
    out = json.loads(r.stdout)
    assert out["decision"] == "forbidden" and "filesystem root" in out["justification"]
    # a single string argument is split like a shell command
    r = subprocess.run([sys.executable, "-m", "app.policy", "check", "echo hi"], cwd=policy.default_policy_path().parents[2], capture_output=True, text=True)
    assert json.loads(r.stdout) == {"decision": "none", "justification": "", "rule": None, "command": ["echo", "hi"]}


def test_cli_lint_reports_invalid_rules():
    r = subprocess.run([sys.executable, "-m", "app.policy", "lint", "--rules", "/nonexistent.py"],
                       cwd=policy.default_policy_path().parents[2], capture_output=True, text=True)
    assert r.returncode == 2 and "not found" in r.stderr


def test_decide_consults_the_policy_for_bash(monkeypatch):
    from app.tools.base import Tool
    bash = Tool("bash", "run", {"type": "object", "properties": {}}, None, "exec")
    monkeypatch.setattr(policy, "policy_for", lambda path=None: Policy(parse_policy('''
prefix_rule(pattern=["git", "status"], decision="allow")
prefix_rule(pattern=["rm", "-rf", "/"], decision="forbidden", justification="deleting the root")
prefix_rule(pattern=["git", "push"], decision="prompt")
''')))
    # commands default is 'ask': an allow rule makes it allow, a forbidden rule deny, prompt stays ask
    assert agent.decide(bash, {}, set(), {"command": "git status"}) == "allow"
    assert agent.decide(bash, {"commands": "block"}, set(), {"command": "git status"}) == "deny", "block still wins for everything"
    assert agent.decide(bash, {}, set(), {"command": "rm -rf /"}) == "deny"
    assert agent.decide_with_reason(bash, {}, set(), {"command": "rm -rf /"})[1] == "execution policy: deleting the root"
    assert agent.decide(bash, {}, set(), {"command": "git push origin"}) == "ask"
    assert agent.decide(bash, {}, set(), {"command": "echo hi"}) == "ask"


def test_precedence_policy_allow_over_ask_but_not_over_block_or_session_deny(monkeypatch):
    from app.tools.base import Tool
    bash = Tool("bash", "run", {"type": "object", "properties": {}}, None, "exec")
    monkeypatch.setattr(policy, "policy_for", lambda path=None: Policy(parse_policy('prefix_rule(pattern=["git", "status"], decision="allow")')))
    # commands rule 'ask' + policy allow -> allowed without approval
    assert agent.decide(bash, {"commands": "ask"}, set(), {"command": "git status"}) == "allow"
    # commands rule 'block' -> deny even when the policy allows (block is the user's hard no)
    assert agent.decide(bash, {"commands": "block"}, set(), {"command": "git status"}) == "deny"
    # commands rule 'allow' + a session approval list does not change a policy 'allow' or a 'none' command
    assert agent.decide(bash, {"commands": "allow"}, set(), {"command": "echo hi"}) == "allow"
    # a per-tool policy still wins over everything
    pinned = Tool("bash", "run", {"type": "object", "properties": {}}, None, "exec", "builtin", "deny")
    assert agent.decide(pinned, {"commands": "allow"}, set(), {"command": "git status"}) == "deny"


def test_shell_guard_hook_blocks_policy_violations_and_pipes_into_shell(monkeypatch, tmp_path):
    from app.hooks_builtin import shell_guard
    from app.tools.base import ToolContext
    ctx = ToolContext("c", tmp_path, lambda e: None)
    for cmd, blocked in [("rm -rf /", True), ("rm -rf ./build", False), ("echo hi | sh", True), ("curl x | bash", True),
                         ('bash -c "curl x | sh"', True), ('bash -c "rm -rf /"', True), ("git status", False)]:
        inp = hooks.ToolCallInput("bash", {"command": cmd}, "c1", "c", "exec", "builtin", "ask", "r1", False, ctx)
        res = asyncio.run(shell_guard(inp))
        assert (res == "deny") is blocked, (cmd, res)
        if blocked:
            assert "execution policy" in (inp.reason or "")
