"""Contract guard (no DB needed): the committed OpenAPI snapshot must match the code, and every operation must be typed and secured."""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_snapshot_is_current():
    r = subprocess.run([sys.executable, "scripts/export_openapi.py", "--check"], cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_every_operation_is_typed_and_secured():
    spec = json.loads((ROOT.parent / "docs" / "api" / "openapi.v1.json").read_text("utf-8"))
    assert spec["components"]["securitySchemes"]["APIKeyHeader"]["name"] == "X-API-Key"
    untyped = []
    for path, ops in spec["paths"].items():
        for method, op in ops.items():
            ok = next((c for code, c in op["responses"].items() if code.startswith("2")), {})
            if not ok.get("content"):
                untyped.append(f"{method.upper()} {path}")
            elif "schema" not in next(iter(ok["content"].values())) or next(iter(ok["content"].values()))["schema"] == {}:
                untyped.append(f"{method.upper()} {path}")
            if path.startswith("/api"):
                assert op.get("security"), f"{method} {path} is not secured"
    assert not untyped, "untyped responses: " + ", ".join(untyped)


def test_sse_event_union_is_documented():
    spec = json.loads((ROOT.parent / "docs" / "api" / "openapi.v1.json").read_text("utf-8"))
    assert "RunEvent" in spec["components"]["schemas"] and "Done" in spec["components"]["schemas"]
