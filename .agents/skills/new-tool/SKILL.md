---
name: new-tool
description: Add or change an agent tool (built-in or MCP catalog entry) in the back-end, including its autonomy category, schema, UI label and tests. Use when the agent needs a new capability or a tool must be reclassified.
---

# New agent tool

1. **Define it** in `back/app/tools/builtin.py`: an `async def handler(args, ctx) -> str` plus a `Tool(name, description, obj({...}, required), handler, access)` entry in `BUILTIN`. `access` is one of `read` (inspects) · `internal` (agent bookkeeping, never asks) · `write` (changes files/state) · `exec` (runs code / external side effects). Raise `ToolError` with a message safe to show the model. Truncate output (`truncate`). Treat everything the tool fetches as **untrusted data**.
2. **Classify it** in `category()` (`back/app/agent.py`): it must map to one of the 7 autonomy categories (`files_read, files_write, commands, web, connectors_read, connectors_write, schedule`) or be `internal`. Adding a *new* category means: `DEFAULT_RULES` in `core.py`, `RulesConfig` in `schemas.py`, `RULE_CATS` in `front/src/lib/api.ts`, then `api-contract-sync`. Default for anything with side effects is **ask**.
3. **Confinement**: file paths go through `safe_path`; network goes through `_check_host` (no private ranges); no shell string built from model output without the `commands` rule.
4. **Unattended runs** (`ctx.headless`): the tool must behave when nobody can answer; approvals wait in the Inbox.
5. **UI label**: add a human label in `front/src/components/ToolCard.tsx` (`LABEL`) and, if args have a good one-line summary, in `summary()`.
6. **Tests**: extend `back/tests/e2e.py` (scripted fake provider calls the tool; assert allow / ask / block behaviors). Run `pytest tests/test_contract.py` and `python tests/e2e.py`.
7. **MCP catalog entries** (`back/app/tools/catalog.json`): `verified:false` until actually connected and exercised; never ship tokens; OAuth-only servers are marked `auth:"oauth"` (unsupported).
8. Docs: `docs/system-spec.md` (tool table) and `docs/decisions.md` if a rule changed.
