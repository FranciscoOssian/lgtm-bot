"""Shared services: events, model resolution/routing, usage accounting."""
import re

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .db import SessionLocal
from .models import Conversation, Event, ModelConfig, Provider, Setting, Usage
from .providers import ProviderSpec
from .security import decrypt
from .workspace import scoped


async def emit_event(scope_type: str, scope_id: str | None, type_: str, payload: dict) -> None:
    try:
        async with SessionLocal() as s:
            s.add(Event(scope_type=scope_type, scope_id=scope_id, type=type_, payload=payload))
            await s.commit()
    except Exception:  # tracing must never break a run
        pass


async def get_setting(s: AsyncSession, key: str, default: dict | None = None) -> dict:
    row = await s.get(Setting, key)
    return row.value if row else (default or {})


async def put_setting(s: AsyncSession, key: str, value: dict) -> None:
    row = await s.get(Setting, key)
    if row:
        row.value = value
    else:
        s.add(Setting(key=key, value=value))
    await s.commit()


async def spec_for(s: AsyncSession, model_cfg_id: str) -> tuple[ModelConfig, Provider, ProviderSpec] | None:
    mc = await s.get(ModelConfig, model_cfg_id)
    if not mc or not mc.enabled:
        return None
    prov = await s.get(Provider, mc.provider_id)
    if not prov or not prov.enabled:
        return None
    return mc, prov, ProviderSpec(prov.kind, prov.base_url, decrypt(prov.api_key_enc), mc.model_id, mc.max_output, mc.params or {})


async def role_model_id(s: AsyncSession, role: str) -> str | None:
    roles = await get_setting(s, "roles")
    if roles.get(role):
        return roles[role]
    if role == "embedding":
        return None
    if role != "chat" and roles.get("chat"):
        return roles["chat"]
    r = await s.execute(select(ModelConfig).where(ModelConfig.enabled.is_(True)).order_by(ModelConfig.label).limit(1))
    mc = r.scalar_one_or_none()
    return mc.id if mc else None


_COMPLEX = re.compile(r"(refactor|architecture|design|debug|algorithm|prove|analy[sz]e|optimi[sz]e|migrate|implement|step by step|"
                      r"arquitetura|depur|implement|otimiz|analis)", re.I)


async def route_model(s: AsyncSession, conv: Conversation, text: str, override: str | None) -> tuple[str | None, dict]:
    """Model selection: explicit override > conversation choice > auto-routing (optional) > role default."""
    if override:
        return override, {"reason": "user override"}
    if conv.model_config_id:
        return conv.model_config_id, {"reason": "conversation setting"}
    routing = await get_setting(s, "routing")
    if routing.get("auto"):
        long_or_code = len(text) > 1500 or "```" in text or bool(_COMPLEX.search(text))
        tier = "complex" if long_or_code else ("light" if len(text) < 60 else "default")
        r = await s.execute(select(ModelConfig).where(ModelConfig.enabled.is_(True), ModelConfig.tier == tier, ModelConfig.supports_tools.is_(True)).limit(1))
        mc = r.scalar_one_or_none()
        if mc:
            return mc.id, {"reason": "auto-routing", "tier": tier}
    return await role_model_id(s, "chat"), {"reason": "default chat role"}


async def record_usage(mc: ModelConfig, prov: Provider, purpose: str, usage: dict, duration_ms: int,
                       conversation_id: str | None = None, task_run_id: str | None = None) -> dict:
    inp, out, cached = usage.get("input", 0) or 0, usage.get("output", 0) or 0, usage.get("cached", 0) or 0
    cost = ((inp - cached) * mc.price_in + cached * (mc.price_cached or mc.price_in) + out * mc.price_out) / 1_000_000
    async with SessionLocal() as s:
        s.add(Usage(provider=prov.name, model=mc.model_id, purpose=purpose, input_tokens=inp, output_tokens=out,
                    cached_tokens=cached, cost=cost, duration_ms=duration_ms, conversation_id=conversation_id, task_run_id=task_run_id))
        await s.commit()
    return {"input": inp, "output": out, "cached": cached, "cost": cost, "duration_ms": duration_ms}


DEFAULT_RULES = {"files_read": "allow", "files_write": "ask", "commands": "ask", "web": "allow",
                 "connectors_read": "allow", "connectors_write": "ask", "schedule": "allow"}


async def get_rules(s: AsyncSession) -> dict:
    return {**DEFAULT_RULES, **(await get_setting(s, "rules"))}


async def agent_paused(s: AsyncSession) -> bool:
    return bool((await get_setting(s, "agent")).get("paused"))


_provider_key_status: int | None = None


def invalidate_provider_key_cache() -> None:
    """Drop the cached `keys_unreadable` count after provider configuration changes (single-worker process cache)."""
    global _provider_key_status
    _provider_key_status = None


async def unreadable_provider_keys(s: AsyncSession) -> int:
    """Number of providers whose stored key cannot be decrypted; cached until provider config changes."""
    global _provider_key_status
    if _provider_key_status is None:
        rows = (await s.execute(select(Provider))).scalars().all()
        _provider_key_status = sum(1 for p in rows if p.api_key_enc and not decrypt(p.api_key_enc))
    return _provider_key_status


async def main_conversation_id(s: AsyncSession) -> str:
    r = await s.execute(select(Conversation).where(Conversation.kind == "main", scoped(Conversation)).limit(1))
    c = r.scalar_one_or_none()
    if not c:
        c = Conversation(kind="main", title="Main thread")
        s.add(c)
        await s.commit()
    return c.id
