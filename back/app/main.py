import asyncio
import hmac
import logging
from contextlib import asynccontextmanager

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.utils import get_openapi
from sqlalchemy import select

from . import registry
from .config import get_settings
from .core import get_setting
from .db import SessionLocal, init_db
from .models import Task
from .routes import agents, chat, data, files, push, workspaces
from .routes import settings as settings_routes
from .scheduler import run_task, run_worker
from .schemas import RUN_EVENT_ADAPTER, Accepted, Ok
from .security import require_api_key
from .stt import stt_socket


async def _warn_unreadable_keys() -> None:
    """The commonest setup trap: a new .env (new SECRET_KEY) on an old database volume. Say it plainly in the logs; the UI says it too."""
    from .db import SessionLocal
    from .models import Provider
    from .security import decrypt
    try:
        async with SessionLocal() as s:
            bad = [p.name for p in (await s.execute(select(Provider))).scalars().all() if p.api_key_enc and not decrypt(p.api_key_enc)]
        if bad:
            logging.getLogger("setup").warning("Stored API keys for %s cannot be read: SECRET_KEY changed since they were saved. "
                                               "Restore the old SECRET_KEY in .env, or enter the keys again in Settings → Models.", ", ".join(bad))
    except Exception:  # noqa: BLE001 - a warning must never stop startup
        pass


async def _load_registry_url() -> None:
    """Registry URLs saved from the UI win over REGISTRY_URL (legacy single `url` is still read)."""
    try:
        async with SessionLocal() as s:
            cfg = await get_setting(s, "registry")
        urls = cfg.get("urls") if isinstance(cfg.get("urls"), list) else None
        if urls is None and cfg.get("url"):
            urls = [cfg["url"]]
        registry.cache.configure(urls or None)
    except Exception:  # noqa: BLE001
        pass


async def _fail_running_agents() -> None:
    """Agents that were running when the backend stopped cannot continue: mark them failed and report to their parent."""
    from . import mailbox
    from .models import Conversation
    async with SessionLocal() as s:
        rows = (await s.execute(select(Conversation).where(Conversation.agent_status == "running"))).scalars().all()
        parent_ids = {c.parent_id for c in rows if c.parent_id}
        existing = set((await s.execute(select(Conversation.id).where(Conversation.id.in_(parent_ids)))).scalars().all()) if parent_ids else set()
        posts = []
        for c in rows:
            c.agent_status = "failed"
            if c.parent_id in existing:
                posts.append((c.parent_id, c.id))
        await s.commit()
    for parent_id, child_id in posts:
        await mailbox.post(parent_id, "Agent stopped: interrupted by backend restart.", from_id=child_id)


@asynccontextmanager
async def lifespan(app: FastAPI):
    st = get_settings()
    if st.secret_key == "change-me" or st.api_key == "change-me":
        raise RuntimeError("Set SECRET_KEY and API_KEY (run ./setup.sh, or set them in the environment)")
    await init_db()
    await _fail_running_agents()
    await _warn_unreadable_keys()
    st.workspace  # ensure exists
    await _load_registry_url()
    registry.cache.kick()  # download the connector registry in the background when it is missing or old; never blocks startup
    worker = asyncio.create_task(run_worker()) if st.embedded_worker else None
    yield
    if worker:
        worker.cancel()


app = FastAPI(title="Personal Agent API", version="1.0.0", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None,
              description="Backend of the personal agent. All /api routes need the X-API-Key header. The contract snapshot lives in docs/api/openapi.v1.json "
                          "(see docs/api-contract.md for what OpenAPI cannot express: the audio WebSocket and webhook triggers).")
app.add_middleware(CORSMiddleware, allow_origins=get_settings().origins, allow_methods=["*"], allow_headers=["*"])

api = APIRouter(prefix="/api", dependencies=[Depends(require_api_key)])
for mod in (chat, agents, settings_routes, data, files, push):
    api.include_router(mod.r, dependencies=[Depends(workspaces.use_workspace)])
api.include_router(workspaces.r)


def build_openapi() -> dict:
    """OpenAPI document = routes + the SSE event union (`RunEvent`), which no route returns directly."""
    if app.openapi_schema:
        return app.openapi_schema
    schema = get_openapi(title=app.title, version=app.version, description=app.description, routes=app.routes)
    ev = RUN_EVENT_ADAPTER.json_schema(ref_template="#/components/schemas/{model}")
    defs = ev.pop("$defs", {})
    comps = schema.setdefault("components", {}).setdefault("schemas", {})
    comps.update(defs)
    comps["RunEvent"] = ev
    app.openapi_schema = schema
    return schema


@api.get("/openapi.json", include_in_schema=False)
async def openapi_json():
    return build_openapi()


app.include_router(api)


@app.get("/health", response_model=Ok, summary="Liveness (public, no key)")
async def health():
    return {"ok": True}


@app.post("/hooks/{task_id}", response_model=Accepted, summary="Webhook trigger for an event task (secured by the per-task ?token=, not the API key)")  # event trigger: protected by a per-task secret token, not the API key
async def hook(task_id: str, token: str, request: Request):
    async with SessionLocal() as s:
        t = await s.get(Task, task_id)
        if not t or t.trigger_type != "event" or not t.enabled or not hmac.compare_digest(token, t.hook_token):
            raise HTTPException(404)
        if t.status == "running":
            raise HTTPException(409, "already running")
    asyncio.create_task(run_task(task_id, "event"))
    return {"accepted": True}


@app.websocket("/ws/stt")
async def ws_stt(ws: WebSocket, ticket: str, provider: str | None = None, model: str | None = None, lang: str | None = None):
    await stt_socket(ws, ticket, provider, model, lang)
