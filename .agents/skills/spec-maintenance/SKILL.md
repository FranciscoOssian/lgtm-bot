---
name: spec-maintenance
description: Keep specs and docs in sync with the code. Use after any change that alters behavior, rules, design tokens, architecture, conventions, API assumptions, or when a decision/post-mortem should be recorded.
---

# Spec maintenance

Docs exist so the project can be regenerated from text and any agent has full context. Stale docs are bugs.

| If you changed… | Update |
|---|---|
| user-visible behavior, journeys, scope | `docs/product-spec.md` (and `front/docs/product-spec.md` / `back/docs/product-spec.md` summaries) |
| architecture, run lifecycle, algorithms, constants, commands | `docs/system-spec.md` (+ per-folder summary) |
| interaction patterns, mobile/PWA rules, anti-patterns | `front/docs/ux-guidelines.md` |
| tokens, components | `front/docs/design-system.md` **and** `front/src/app/globals.css` |
| API usage or contract digest | `docs/api-contract.md`, `docs/api/openapi.v1.json` |
| a decision, post-mortem or assumption | append to `docs/decisions.md` (D-xx / A-xx: context → decision → consequence) |
| verified / unverified status | `docs/gaps.md` (never claim a check that was not run) |
| a capability agents should know | `AGENTS.md` and, if procedural, a skill in `.agents/skills/` then `npm run skills:sync` |

Rules: concrete (real values, names, paths), English, concise. Never document guesses as facts: mark them as assumptions with the exact place in code to change. If docs and code disagree: OpenAPI wins for API facts, code wins for current behavior — fix the docs in the same change.
