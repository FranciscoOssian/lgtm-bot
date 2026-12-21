#!/usr/bin/env bash
# Quality gate for lgtm-bot. Run from anywhere:  scripts/quality.sh [fast|full]
#
#   fast  (default)  ruff (back-end lint: dead imports, undefined names, import order, bugbear) + tsc (front-end types)
#   full             fast + import-linter (layer contract: routes are a leaf) + contract test + back-end unit tests
#                    + front-end build + browser smoke test (mock API, desktop + mobile, light + dark)
#
# Anything that needs a real Postgres / real providers is NOT here: see docs/gaps.md and back/tests/e2e.py.
set -uo pipefail
cd "$(dirname "$0")/.."
ROOT="$PWD"
MODE="${1:-fast}"
fail=0

step() {  # step <label> <command...>: run and report, never stop the gate at the first failure
  local label="$1"; shift
  echo "── $label"
  if "$@"; then echo "   ok"; else echo "   FAILED: $label"; fail=1; fi
}

if [ -x "$ROOT/back/.venv/bin/ruff" ]; then
  step "ruff (back)" bash -c "cd '$ROOT/back' && .venv/bin/ruff check"
else
  step "ruff (back)" bash -c "cd '$ROOT/back' && ruff check"
fi
step "tsc (front)" bash -c "cd '$ROOT/front' && npm run --silent typecheck"

if [ "$MODE" = "full" ]; then
  step "import-linter (layer contract)" bash -c "cd '$ROOT/back' && .venv/bin/lint-imports --no-cache"
  step "contract test (back)" bash -c "cd '$ROOT/back' && .venv/bin/python -m pytest tests/test_contract.py -q -p no:cacheprovider"
  step "back-end unit tests" bash -c "cd '$ROOT/back' && .venv/bin/python -m pytest tests -q -p no:cacheprovider --ignore=tests/test_startup.py --deselect tests/test_registry.py::test_download_saves_copy_and_failure_keeps_list"
  step "front build" bash -c "cd '$ROOT/front' && npm run --silent build"
  step "front verify (mock API, desktop + mobile, light + dark)" bash -c "cd '$ROOT/front' && npm run --silent verify"
fi

if [ "$fail" -ne 0 ]; then echo "quality: FAILED"; exit 1; fi
echo "quality: OK ($MODE)"
