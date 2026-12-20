"""Write (or --check) the contract snapshot: ../docs/api/openapi.v1.json.
   python scripts/export_openapi.py            # regenerate (keeps the old one as openapi.v1.previous.json when it changed)
   python scripts/export_openapi.py --check    # exit 1 if the snapshot is stale (used by tests/test_contract.py and CI)
Needs no database and no secrets."""
import json
import os
import shutil
import sys
from pathlib import Path

os.environ.setdefault("SECRET_KEY", "export")
os.environ.setdefault("API_KEY", "export")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.main import build_openapi  # noqa: E402

OUT = Path(__file__).resolve().parent.parent.parent / "docs" / "api" / "openapi.v1.json"
new = json.dumps(build_openapi(), indent=2, sort_keys=True, ensure_ascii=False) + "\n"
if "--check" in sys.argv:
    ok = OUT.exists() and OUT.read_text("utf-8") == new
    print("openapi snapshot up to date" if ok else "openapi snapshot is STALE: run python scripts/export_openapi.py")
    sys.exit(0 if ok else 1)
OUT.parent.mkdir(parents=True, exist_ok=True)
if OUT.exists() and OUT.read_text("utf-8") != new:
    shutil.copy(OUT, OUT.with_name("openapi.v1.previous.json"))
OUT.write_text(new, "utf-8")
print(f"wrote {OUT} ({len(json.loads(new)['paths'])} paths, {len(json.loads(new)['components']['schemas'])} schemas)")
