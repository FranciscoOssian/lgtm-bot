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
