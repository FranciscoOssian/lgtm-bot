"""List, create and delete Workspaces, and select the one a request works in."""
import asyncio
import shutil
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..db import SessionLocal, get_session
from ..models import Conversation, Memory, Notification, Setting, Task, Workspace
from ..schemas import Ok
from ..workspace import DEFAULT, use

r = APIRouter()


class WorkspaceIn(BaseModel):
    name: str = Field(max_length=40)


class WorkspaceOut(BaseModel):
    id: str
    name: str
    pending: int = 0  # approvals waiting there


async def use_workspace(request: Request) -> None:
    ws_id = request.headers.get("x-workspace-id") or DEFAULT
    if ws_id != DEFAULT:
        async with SessionLocal() as s:
            if not await s.get(Workspace, ws_id):
                raise HTTPException(409, {"code": "unknown_workspace", "message": "This workspace does not exist."})
    use(ws_id)


@r.get("/workspaces", response_model=list[WorkspaceOut])
async def list_workspaces(s: AsyncSession = Depends(get_session)):
    from ..agent import PENDING
    rows = (await s.execute(select(Workspace).order_by(Workspace.created_at))).scalars().all()
    return [{"id": w.id, "name": w.name, "pending": sum(1 for p in PENDING.values() if p.get("workspace_id", DEFAULT) == w.id)}
            for w in rows]


@r.post("/workspaces", response_model=WorkspaceOut)
async def create_workspace(b: WorkspaceIn, s: AsyncSession = Depends(get_session)):
    name = b.name.strip()
    if not name:
        raise HTTPException(422, "name required")
    if (await s.execute(select(Workspace.id).where(func.lower(Workspace.name) == name.lower()))).first():
        raise HTTPException(409, "a workspace with this name already exists")
    w = Workspace(name=name)
    s.add(w)
    await s.commit()
    return {"id": w.id, "name": w.name}


async def _stop_runs(conversation_ids: list[str]) -> None:
    """Cancel what is running there and wait for it, so nothing keeps writing to rows about to be deleted."""
    from ..agent import MANAGER
    runs = [run for cid in conversation_ids if (run := MANAGER.active(cid))]
    for run in runs:
        run.cancel.set()
    tasks = [run.task for run in runs if run.task]
    if not tasks:
        return
    _, stuck = await asyncio.wait(tasks, timeout=10)  # a long tool call does not look at `cancel`
    for t in stuck:
        t.cancel()
    if stuck:
        await asyncio.wait(stuck, timeout=5)


@r.delete("/workspaces/{workspace_id}", response_model=Ok)
async def delete_workspace(workspace_id: str, s: AsyncSession = Depends(get_session)):
    """Permanently removes the Workspace's chats, memory, files, tasks and notifications. Usage history stays."""
    if workspace_id == DEFAULT:
        raise HTTPException(400, "the main workspace cannot be deleted")
    w = await s.get(Workspace, workspace_id)
    if not w:
        raise HTTPException(404)
    mine = Conversation.workspace_id == workspace_id
    ids = list((await s.execute(select(Conversation.id).where(mine))).scalars())
    # First, so the scheduler starts nothing new and a cancelled agent does not wake its parent.
    await s.execute(delete(Task).where(Task.workspace_id == workspace_id))
    await s.execute(update(Conversation).where(mine, Conversation.agent_status == "running").values(agent_status="cancelled"))
    await s.commit()
    await _stop_runs(ids)
    await s.execute(delete(Setting).where(Setting.key.in_([f"extract:{cid}" for cid in ids])))
    await s.execute(delete(Conversation).where(mine))  # messages go with them (ON DELETE CASCADE)
    for model in (Memory, Notification):
        await s.execute(delete(model).where(model.workspace_id == workspace_id))
    await s.delete(w)
    await s.commit()
    folder = Path(get_settings().workspaces_dir).expanduser().resolve() / w.id
    await asyncio.to_thread(shutil.rmtree, folder, ignore_errors=True)
    return {"ok": True}
