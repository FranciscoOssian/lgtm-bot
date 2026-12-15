---
name: browser-verify
description: Verify front-end changes in a real browser using the mock API and the smoke test (npm run verify), at desktop and mobile sizes. Use after changing layout, interactions, tap targets, drawer/sheet/tab bar, streaming chat, PWA files, or when a user reports "I can't tap/click X" or "it looks broken on my phone".
---

# Browser verification

Type-checking and builds do **not** catch overlapping elements stealing taps, z-order, overflow, safe-area problems, SSE timing or PWA breakage.

## Run
```bash
cd front && npm run typecheck && npm run build
npm run verify     # starts tools/mock-api (:4010) + `next start` (:3100), runs tools/verify/smoke.mjs, stops everything
```
- Needs Chrome/Chromium (`CHROME_PATH`, default `/usr/bin/google-chrome`) and `playwright-core` (`npm i -D playwright-core`, or `NODE_PATH` pointing at an install).
- The runner refuses to start if ports 4010/3100 are busy. Screenshots land in `tools/verify/out/` (git-ignored): **open and look at them**, light and dark, desktop and 390×844.

## What the smoke test asserts
No console errors / failed same-origin requests on all 10 routes × (desktop, mobile) × (light, dark); no horizontal overflow; mobile tab bar has 5 items and More opens the drawer; side panel is a bottom sheet on mobile; composer visible and send button is the top element at its centre (hit-test); streamed reply renders; no non-inline tap target < 32px on mobile; manifest (standalone, maskable icon), icons and `sw.js` are served.

## Debugging an interaction bug
1. Reproduce with Playwright. 2. **Hit-test**: `document.elementFromPoint(x, y)` at the centre of what "doesn't work". 3. For hover UI, move in steps and read computed opacity. 4. Screenshot both themes. 5. Fix, then **add a check to `smoke.mjs`** so it cannot regress.

## Keep the mock honest
`tools/mock-api/server.mjs` mirrors the contract; update it with `api-contract-sync`. It is a test double, never a spec.
