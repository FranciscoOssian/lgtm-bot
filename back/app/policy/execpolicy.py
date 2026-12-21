"""Default execution policy for the agent's shell tool (see app/policy.py).

These are the commands the harness refuses or allows *before* the category rules are consulted. The most severe
matching rule wins (forbidden > prompt > allow). Examples (`match` / `not_match`) are validated when the file loads:
a rule whose own examples do not agree with its pattern is rejected.

Add rules here (versioned with the code) or point AGENT_POLICY_FILE at another file; check a command with:
    cd back && python -m app.policy check --rules app/policy/execpolicy.py git status
"""

# Destructive commands that are never allowed, whatever the autonomy rules say.
prefix_rule(
    pattern=["rm", "-rf", "/"],
    decision="forbidden",
    justification="deleting the filesystem root",
    match=[["rm", "-rf", "/"]],
    not_match=[["rm", "-rf", "./build"], ["rm", "-rf", "/tmp/x"]],
)
prefix_rule(
    pattern=["rm", "-rf", "~"],
    decision="forbidden",
    justification="deleting the home directory",
    match=[["rm", "-rf", "~"]],
    not_match=[["rm", "-rf", "~/project/build"]],
)
prefix_rule(
    pattern=["rm", "-rf", "*"],
    decision="forbidden",
    justification="deleting everything in the working directory",
    match=[["rm", "-rf", "*"]],
    not_match=[["rm", "-rf", "*.tmp"]],
)
prefix_rule(
    pattern=["sudo", "rm", "-rf", "/"],
    decision="forbidden",
    justification="deleting the filesystem root with elevated privileges",
    match=[["sudo", "rm", "-rf", "/"]],
)
prefix_rule(
    pattern=["mkfs"],
    decision="forbidden",
    justification="formatting a filesystem",
    match=[["mkfs", "/dev/sda1"]],
    not_match=[["echo", "mkfs"]],
)
prefix_rule(
    pattern=["dd", "if=/dev/zero", "of=/dev/sda"],
    decision="forbidden",
    justification="overwriting a block device",
    match=[["dd", "if=/dev/zero", "of=/dev/sda"]],
    not_match=[["dd", "if=a.img", "of=b.img"]],
)
prefix_rule(
    pattern=["shutdown"],
    decision="forbidden",
    justification="shutting the machine down",
    match=[["shutdown", "-h", "now"]],
)
prefix_rule(
    pattern=["reboot"],
    decision="forbidden",
    justification="rebooting the machine",
    match=[["reboot"]],
)
prefix_rule(
    pattern=["chmod", "-R", "777", "/"],
    decision="forbidden",
    justification="making the filesystem world-writable",
    match=[["chmod", "-R", "777", "/"]],
    not_match=[["chmod", "-R", "777", "./tmp"]],
)
# Piping a downloaded command into a shell is never allowed silently. Rules are token prefixes: a pipe is just a
# token, so the rule names the whole common front (curl/wget, the pipe, the shell). `bash -c "curl … | sh"` is one
# token and is covered by the token check in the bundled shell hook (app/hooks_builtin.py).
prefix_rule(
    pattern=["curl"],
    decision="forbidden",
    justification="downloading and piping a command into a shell",
    match=[["curl", "https://x", "|", "sh"], ["curl", "-fsSL", "https://x", "|", "sudo", "bash"]],
    not_match=[["python", "-c", "print(1)"]],
)
prefix_rule(
    pattern=["wget"],
    decision="forbidden",
    justification="downloading and piping a command into a shell",
    match=[["wget", "-qO-", "https://x", "|", "sh"]],
    not_match=[["echo", "wget"]],
)
prefix_rule(
    pattern=["echo", "hi", "|", "sh"],
    decision="forbidden",
    justification="piping a command into a shell",
    match=[["echo", "hi", "|", "sh"]],
    not_match=[["echo", "hi"]],
)
prefix_rule(
    pattern=["echo", "hi", "|", "bash"],
    decision="forbidden",
    justification="piping a command into a shell",
    match=[["echo", "hi", "|", "bash"]],
    not_match=[["echo", "hi"]],
)
prefix_rule(
    pattern=["echo", "hi", "|", "sudo", "sh"],
    decision="forbidden",
    justification="piping a command into a shell",
    match=[["echo", "hi", "|", "sudo", "sh"]],
)
prefix_rule(
    pattern=["echo", "hi", "|", "sudo", "bash"],
    decision="forbidden",
    justification="piping a command into a shell",
    match=[["echo", "hi", "|", "sudo", "bash"]],
)

# Read-only commands that are always allowed without an approval prompt.
prefix_rule(
    pattern=["git", "status"],
    decision="allow",
    justification="read-only git status",
    match=[["git", "status"], ["git", "status", "-s"]],
)
prefix_rule(pattern=["git", "diff"], decision="allow", justification="read-only git diff", match=[["git", "diff", "--stat"]])
prefix_rule(pattern=["git", "log"], decision="allow", justification="read-only git log", match=[["git", "log", "--oneline", "-5"]])
prefix_rule(pattern=["ls"], decision="allow", justification="listing files", match=[["ls", "-la"]])
prefix_rule(pattern=["pwd"], decision="allow", justification="printing the working directory", match=[["pwd"]])
prefix_rule(pattern=["cat"], decision="allow", justification="reading a file", match=[["cat", "README.md"]])
