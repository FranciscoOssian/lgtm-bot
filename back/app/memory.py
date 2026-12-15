"""Persistent memory: hybrid retrieval (FTS + embeddings, fused with RRF), dedupe, deferred extraction, summaries."""
import json, re, time
import numpy as np
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from .core import emit_event, get_setting, put_setting, record_usage, role_model_id, spec_for
from .db import SessionLocal
from .models import Conversation, Memory, Message, now
from .providers import ProviderError, complete_text, embed_texts

KINDS = {"profile", "episodic", "semantic", "project", "procedural"}
_TRIVIAL = re.compile(r"^\s*(oi|olá|ola|hi|hello|hey|ok|obrigado|thanks|valeu|sim|não|nao|yes|no|continue|continua)\W*$", re.I)


def should_retrieve(text: str) -> bool:
    return len(text.strip()) > 12 and not _TRIVIAL.match(text)


async def embed(s: AsyncSession, texts: list[str]) -> tuple[list[list[float]], str] | None:
    mid = await role_model_id(s, "embedding")
    if not mid:
        return None
    resolved = await spec_for(s, mid)
    if not resolved:
        return None
    mc, prov, spec = resolved
    t0 = time.time()
    try:
        vecs = await embed_texts(spec, texts)
    except ProviderError as e:
        await emit_event("system", None, "embedding_error", {"error": str(e)[:300]})
        return None
    await record_usage(mc, prov, "embedding", {"input": sum(len(t) for t in texts) // 4}, int((time.time() - t0) * 1000))
    return vecs, f"{prov.id}:{mc.model_id}"


def _cos(q: np.ndarray, m: np.ndarray) -> np.ndarray:
    return (m @ q) / (np.linalg.norm(m, axis=1) * np.linalg.norm(q) + 1e-9)


async def search_memory(s: AsyncSession, query: str, mode: str = "hybrid", limit: int = 5,
                        kind: str | None = None, project: str | None = None) -> list[dict]:
    base = select(Memory).where(Memory.invalidated_at.is_(None))
    if kind:
        base = base.where(Memory.kind == kind)
    if project:
        base = base.where(Memory.project == project)
    ranks: dict[str, dict[str, int]] = {}
    rows: dict[str, Memory] = {}

    if mode in ("keyword", "hybrid"):
        tsv = func.to_tsvector("simple", Memory.text)
        tsq = func.websearch_to_tsquery("simple", query)
        res = (await s.execute(base.where(tsv.op("@@")(tsq)).order_by(func.ts_rank_cd(tsv, tsq).desc()).limit(20))).scalars().all()
        if not res:  # lenient fallback: any term as substring
            terms = [t for t in re.findall(r"\w{3,}", query)][:6]
            if terms:
                res = (await s.execute(base.where(or_(*[Memory.text.ilike(f"%{t}%") for t in terms])).limit(20))).scalars().all()
        for i, m in enumerate(res):
            ranks.setdefault(m.id, {})["kw"] = i + 1
            rows[m.id] = m

    if mode in ("semantic", "hybrid"):
        emb = await embed(s, [query])
        if emb:
            (qv,), label = emb
            cand = (await s.execute(base.where(Memory.embedding_model == label, Memory.embedding.is_not(None))
                                    .order_by(Memory.updated_at.desc()).limit(3000))).scalars().all()
            if cand:
                sims = _cos(np.array(qv, dtype=np.float32), np.array([c.embedding for c in cand], dtype=np.float32))
                for i, idx in enumerate(np.argsort(-sims)[:20]):
                    if sims[idx] > 0.2:
                        ranks.setdefault(cand[idx].id, {})["vec"] = i + 1
                        rows[cand[idx].id] = cand[idx]

    scored = sorted(((sum(1 / (60 + r) for r in rk.values()), mid) for mid, rk in ranks.items()), reverse=True)[:limit]
    return [{"id": mid, "kind": rows[mid].kind, "text": rows[mid].text, "project": rows[mid].project,
             "created": rows[mid].created_at.isoformat()[:10], "score": round(sc, 4)} for sc, mid in scored]


async def save_memory(s: AsyncSession, text: str, kind: str = "semantic", project: str | None = None, source: str = "agent") -> tuple[Memory, bool]:
    text = text.strip()[:2000]
    kind = kind if kind in KINDS else "semantic"
    norm = re.sub(r"\W+", " ", text.lower()).strip()
    emb = await embed(s, [text])
    label = emb[1] if emb else None
    vec = emb[0][0] if emb else None
    existing = None
    cands = (await s.execute(select(Memory).where(Memory.invalidated_at.is_(None), Memory.kind == kind).order_by(Memory.updated_at.desc()).limit(500))).scalars().all()
    for c in cands:
        if re.sub(r"\W+", " ", c.text.lower()).strip() == norm:
            existing = c
            break
    if not existing and vec is not None:
        same = [c for c in cands if c.embedding and c.embedding_model == label]
        if same:
            sims = _cos(np.array(vec, dtype=np.float32), np.array([c.embedding for c in same], dtype=np.float32))
            j = int(np.argmax(sims))
            if sims[j] > 0.92:
                existing = same[j]
    if existing:
        existing.text, existing.embedding, existing.embedding_model = text, vec, label
        await s.commit()
        return existing, False
    m = Memory(kind=kind, text=text, project=project, source=source, embedding=vec, embedding_model=label)
    s.add(m)
    await s.commit()
    return m, True


async def reembed_all(s: AsyncSession) -> int:
    rows = (await s.execute(select(Memory).where(Memory.invalidated_at.is_(None)))).scalars().all()
    n = 0
    for i in range(0, len(rows), 64):
        chunk = rows[i:i + 64]
        emb = await embed(s, [m.text for m in chunk])
        if not emb:
            break
        for m, v in zip(chunk, emb[0]):
            m.embedding, m.embedding_model = v, emb[1]
            n += 1
        await s.commit()
    return n


# ---- deferred extraction (lightweight role model, batched; never per message)
EXTRACT_PROMPT = """You extract durable facts worth remembering about the USER from a chat excerpt.
Return ONLY a JSON array (max 5) of {"kind": "profile|episodic|semantic|project|procedural", "text": "..."}.
Rules: only facts the user stated or clearly decided; no secrets, passwords, API keys or ID numbers; no guesses; concise, third person;
skip anything transient. If nothing qualifies return []."""


async def maybe_extract(conversation_id: str) -> None:
    try:
        async with SessionLocal() as s:
            conv = await s.get(Conversation, conversation_id)
            if not conv or conv.kind != "chat":
                return
            cur = (await get_setting(s, f"extract:{conversation_id}")).get("seq", 0)
            msgs = (await s.execute(select(Message).where(Message.conversation_id == conversation_id, Message.seq > cur).order_by(Message.seq))).scalars().all()
            if len(msgs) < 6:
                return
            mid = await role_model_id(s, "extraction")
            resolved = await spec_for(s, mid) if mid else None
            if not resolved:
                return
            mc, prov, spec = resolved
            excerpt = "\n".join(f"{m.role.upper()}: {m.text[:800]}" for m in msgs if m.text)[:8000]
            t0 = time.time()
            out, usage = await complete_text(spec, EXTRACT_PROMPT, excerpt)
            await record_usage(mc, prov, "extraction", usage, int((time.time() - t0) * 1000), conversation_id)
            await put_setting(s, f"extract:{conversation_id}", {"seq": msgs[-1].seq})
            m = re.search(r"\[.*\]", out, re.S)
            items = json.loads(m.group(0)) if m else []
            for it in items[:5]:
                if isinstance(it, dict) and it.get("text"):
                    await save_memory(s, it["text"], it.get("kind", "semantic"), source="extraction")
            await emit_event("conversation", conversation_id, "memory_extraction", {"saved": len(items)})
    except Exception as e:  # best effort
        await emit_event("conversation", conversation_id, "memory_extraction_error", {"error": str(e)[:200]})


async def maybe_summarize(conversation_id: str, history_budget: int) -> None:
    """Fold old messages into conversation.summary once raw history exceeds ~1.5x the budget."""
    try:
        async with SessionLocal() as s:
            conv = await s.get(Conversation, conversation_id)
            msgs = (await s.execute(select(Message).where(Message.conversation_id == conversation_id, Message.seq > conv.summary_upto_seq).order_by(Message.seq))).scalars().all()
            size = lambda m: (len(m.text) + len(json.dumps(m.tool_calls))) // 4
            if sum(size(m) for m in msgs) < history_budget * 1.5:
                return
            keep, acc = [], 0
            for m in reversed(msgs):
                acc += size(m)
                keep.append(m)
                if acc >= history_budget // 2:
                    break
            keep.reverse()
            while keep and keep[0].role != "user":
                keep.pop(0)
            if not keep or keep[0].seq == msgs[0].seq:
                return
            old = [m for m in msgs if m.seq < keep[0].seq]
            mid = await role_model_id(s, "summarization")
            resolved = await spec_for(s, mid) if mid else None
            if not resolved:
                return
            mc, prov, spec = resolved
            transcript = "\n".join(f"{m.role.upper()}: {m.text[:1200]}" + "".join(f"\n[tool {c['name']}]" for c in m.tool_calls) for m in old)[:24000]
            t0 = time.time()
            out, usage = await complete_text(
                spec, "Summarize the conversation so far for your own future context. Keep decisions, facts, file paths, open tasks. Max 400 words.",
                f"Previous summary:\n{conv.summary}\n\nNew messages:\n{transcript}")
            await record_usage(mc, prov, "summary", usage, int((time.time() - t0) * 1000), conversation_id)
            conv.summary, conv.summary_upto_seq = out.strip(), old[-1].seq
            await s.commit()
            await emit_event("conversation", conversation_id, "summarized", {"messages": len(old)})
    except Exception as e:
        await emit_event("conversation", conversation_id, "summary_error", {"error": str(e)[:200]})
