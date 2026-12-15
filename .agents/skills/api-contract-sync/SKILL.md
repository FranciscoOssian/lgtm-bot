---
name: api-contract-sync
description: Keep back-end and front-end in sync through the OpenAPI contract. Use whenever you add or change a route, request/response schema, enum or SSE event, or when a new OpenAPI snapshot arrives. The contract is typed on the back-end and consumed type-checked on the front-end.
---

# API contract sync

The OpenAPI snapshot `docs/api/openapi.v1.json` is the **only** source of truth shared by back and front. If the contract is not typed, the back-end is "prototype", not done.

## Changing the API (back-end side)

1. Every route has `response_model=` (Pydantic model in `back/app/schemas.py`) and typed request bodies. Enums are `Literal[...]`. No bare `dict` responses, no manual `if x not in (...)` validation that the schema could express.
2. SSE events are models in `schemas.py` combined in the `RunEvent` discriminated union (`type` is the discriminator). A new event = a new model added to the union.
3. Protected routes use `Security(require_api_key)` (scheme `APIKeyHeader`). Public routes (`/health`, `/hooks/{task}`) are the explicit exception.
4. Export: `cd back && python scripts/export_openapi.py` (keeps `openapi.v1.previous.json` when something changed). `pytest tests/test_contract.py` must pass.
5. Run `python tests/e2e.py` — response validation errors show up in the back-end log as `ResponseValidationError`.

## Consuming it (front-end side)

1. `cd front && npm run gen:api` → `src/lib/api/schema.d.ts` (never edit by hand). Optionally `npm run api:diff` to see what changed structurally.
2. `npm run typecheck` and **follow the errors**: the typed client (`api.get/post/put/patch/delete(path, {path, query, json})`) rejects unknown paths, missing params, wrong bodies and mis-typed responses.
3. Use `S["SchemaName"]` for types (never re-declare shapes by hand; `src/lib/types.ts` only holds UI-side derivations). No `any`, no `as` to silence a contract error — fix the back-end instead.
4. Non-JSON endpoints (SSE stream, file download, WebSocket) are not callable through `api`: use `runStreamUrl` / `fileDownloadUrl` / `lib/dictation.ts`. They are documented in `docs/api-contract.md`.
5. Update the test double `front/tools/mock-api/server.mjs` to mirror the change (keep it honest: it is a double, not a spec) and run `npm run verify`.

## Docs

`docs/api-contract.md` (digest + date), `docs/decisions.md` (anything the contract cannot express = a decision or an assumption entry), product/system spec if behavior changed. Report: what changed in the contract, what you adapted, assumptions made.
