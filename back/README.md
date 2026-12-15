# back — agent backend

FastAPI + LangGraph harness. Docs: `docs/system-spec.md`, `docs/product-spec.md`.

**Docker:** built from the repo root with `docker compose up -d --build` (see `../README.md`).

**Without Docker**
```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env     # set SECRET_KEY and API_KEY to long random values; the server refuses to start with the defaults
uvicorn app.main:app --host 127.0.0.1 --port 8000
```
Needs a Postgres reachable at `DATABASE_URL` (schema is created on start).

**Tests:** `tests/e2e.py` runs against a live backend + `tests/fake_provider.py` (a scripted OpenAI-compatible server, port 9101) — no real model needed. Start Postgres, the backend with `API_KEY=testkey`, then `python tests/fake_provider.py`-style uvicorn on 9101, then `python tests/e2e.py`.
