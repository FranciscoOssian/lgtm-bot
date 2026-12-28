from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from .config import get_settings

engine = create_async_engine(get_settings().database_url, pool_size=10, max_overflow=10, pool_pre_ping=True)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


class Base(DeclarativeBase):
    pass


async def init_db() -> None:
    from . import models  # noqa: F401
    async with engine.begin() as conn:
        has_vector = (await conn.execute(text("SELECT 1 FROM pg_extension WHERE extname = 'vector'"))).scalar()
        if not has_vector:
            try:
                await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            except Exception as e:  # noqa: BLE001
                raise RuntimeError("PostgreSQL with the pgvector extension is required. Enable it (CREATE EXTENSION vector) on the database and restart.") from e
        await conn.run_sync(Base.metadata.create_all)
        # Additive upgrade for existing databases (create_all does not alter tables): provider-agnostic connections.
        await conn.execute(text("ALTER TABLE mcp_servers ADD COLUMN IF NOT EXISTS provider VARCHAR DEFAULT 'mcp' NOT NULL"))
        await conn.execute(text("ALTER TABLE mcp_servers ADD COLUMN IF NOT EXISTS integration_key VARCHAR"))
        await conn.execute(text("ALTER TABLE mcp_servers ADD COLUMN IF NOT EXISTS provider_ref JSON DEFAULT '{}'::json"))
        # Additive upgrade for existing databases: push subscriptions remember the app origin, browser profile and VAPID key.
        await conn.execute(text("ALTER TABLE push_subscriptions ADD COLUMN IF NOT EXISTS origin VARCHAR DEFAULT '' NOT NULL"))
        await conn.execute(text("ALTER TABLE push_subscriptions ADD COLUMN IF NOT EXISTS device_id VARCHAR"))
        await conn.execute(text("ALTER TABLE push_subscriptions ADD COLUMN IF NOT EXISTS vapid_key VARCHAR DEFAULT '' NOT NULL"))
        await conn.execute(text("ALTER TABLE conversations ADD COLUMN IF NOT EXISTS active_tools JSON DEFAULT '{}'::json NOT NULL"))
        await conn.execute(text("ALTER TABLE conversations ADD COLUMN IF NOT EXISTS parent_id VARCHAR"))
        await conn.execute(text("ALTER TABLE conversations ADD COLUMN IF NOT EXISTS root_id VARCHAR"))
        await conn.execute(text("ALTER TABLE conversations ADD COLUMN IF NOT EXISTS depth INTEGER DEFAULT 0 NOT NULL"))
        await conn.execute(text("ALTER TABLE conversations ADD COLUMN IF NOT EXISTS agent_status VARCHAR"))
        await conn.execute(text("ALTER TABLE conversations ADD COLUMN IF NOT EXISTS agent_config JSON DEFAULT '{}'::json NOT NULL"))
        # Workspaces: rows that existed before belong to the first one, "default".
        for table in ("conversations", "memories", "tasks", "notifications"):
            await conn.execute(text(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS workspace_id VARCHAR DEFAULT 'default' NOT NULL"))
            await conn.execute(text(f"CREATE INDEX IF NOT EXISTS ix_{table}_workspace_id ON {table} (workspace_id)"))
        await conn.execute(text("INSERT INTO workspaces (id, name, created_at) VALUES ('default', 'Main', now()) ON CONFLICT (id) DO NOTHING"))
        coltype = (await conn.execute(text(
            "SELECT format_type(a.atttypid, a.atttypmod) FROM pg_attribute a "
            "WHERE a.attrelid = 'memories'::regclass AND a.attname = 'embedding' AND NOT a.attisdropped"
        ))).scalar_one_or_none()
        if coltype and not coltype.startswith("vector"):
            # One-way type upgrade from the old float array; reversible with:
            # ALTER TABLE memories ALTER COLUMN embedding TYPE double precision[] USING CAST(embedding AS real[])::double precision[]
            await conn.execute(text("ALTER TABLE memories ALTER COLUMN embedding TYPE vector USING CAST(CAST(embedding AS real[]) AS vector)"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS memories_embedding_model_idx ON memories (embedding_model) WHERE embedding IS NOT NULL AND invalidated_at IS NULL"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS memories_pinned_idx ON memories (kind, updated_at DESC) WHERE invalidated_at IS NULL"))


async def get_session():
    async with SessionLocal() as s:
        yield s
