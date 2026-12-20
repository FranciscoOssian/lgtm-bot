"""The agent's workspace ("its computer"): browse, preview, download. Confined to WORKSPACE_DIR."""
import mimetypes

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse

from ..config import get_settings
from ..schemas import FileContent, FileEntry

r = APIRouter()
SKIP = {"node_modules", "__pycache__", ".venv"}


def _safe(path: str):
    root = get_settings().workspace.resolve()
    full = (root / path).resolve()
    if full != root and root not in full.parents:
        raise HTTPException(400, "path outside workspace")
    return root, full


@r.get("/files", response_model=list[FileEntry], summary="The agent's workspace (flat list, max 1000 entries)")
async def list_files():
    root = get_settings().workspace.resolve()
    out = []
    for f in sorted(root.rglob("*")):
        rel = f.relative_to(root)
        if any(p in SKIP or p.startswith(".git") for p in rel.parts):
            continue
        out.append({"path": rel.as_posix(), "dir": f.is_dir(), "size": f.stat().st_size if f.is_file() else 0, "mtime": f.stat().st_mtime})
        if len(out) >= 1000:
            break
    return out


@r.get("/files/content", response_model=FileContent, summary="Text preview (first 1 MB)")
async def file_content(path: str = Query(max_length=500)):
    _, f = _safe(path)
    if not f.is_file():
        raise HTTPException(404)
    size = f.stat().st_size
    head = f.read_bytes()[:1_000_000]
    if b"\x00" in head[:4096]:
        return {"path": path, "size": size, "binary": True, "text": ""}
    return {"path": path, "size": size, "binary": False, "truncated": size > 1_000_000, "text": head.decode("utf-8", "replace")}


@r.get("/files/download", response_class=FileResponse, summary="Download a file", responses={200: {"content": {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}}}})
async def file_download(path: str = Query(max_length=500)):
    _, f = _safe(path)
    if not f.is_file():
        raise HTTPException(404)
    return FileResponse(f, filename=f.name, media_type=mimetypes.guess_type(f.name)[0] or "application/octet-stream")
