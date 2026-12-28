"""One Workspace must not see another's context. DB tests need DATABASE_URL."""
from sqlalchemy import select
from test_side import NEEDS_DB, _run_db

from app.config import get_settings
from app.core import main_conversation_id
from app.db import SessionLocal
from app.memory import save_memory, search_memory
from app.models import Conversation, Memory, Workspace, uid
from app.workspace import DEFAULT, get_scoped, use


def test_each_workspace_has_its_own_folder(tmp_path, monkeypatch):
    st = get_settings()
    monkeypatch.setattr(st, "workspace_dir", str(tmp_path / "main"))
    monkeypatch.setattr(st, "workspaces_dir", str(tmp_path / "more"))
    try:
        use(DEFAULT)
        assert st.workspace == (tmp_path / "main").resolve()
        use("writing")
        assert st.workspace == (tmp_path / "more" / "writing").resolve()
    finally:
        use(DEFAULT)


@NEEDS_DB
def test_memory_and_chats_stay_in_their_workspace():
    async def go():
        a, b = uid(), uid()
        text = f"The hero of the book is called {uid()}"
        async with SessionLocal() as s:
            s.add_all([Workspace(id=a, name=a), Workspace(id=b, name=b)])
            await s.commit()
            use(a)
            first, _ = await save_memory(s, text)
            main_a = await main_conversation_id(s)
            use(b)
            assert await search_memory(s, text, "keyword") == []
            assert await get_scoped(s, Memory, first.id) is None
            assert await get_scoped(s, Conversation, main_a) is None
            second, created = await save_memory(s, text)  # same words: must not overwrite A's row
            assert created and second.id != first.id
            assert await main_conversation_id(s) != main_a
            rows = (await s.execute(select(Memory.workspace_id).where(Memory.text == text))).scalars().all()
            assert sorted(rows) == sorted([a, b])
        use(DEFAULT)

    _run_db(go)
