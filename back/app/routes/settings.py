from typing import Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core import get_rules, get_setting, invalidate_provider_key_cache, put_setting, spec_for
from ..db import get_session
from ..models import ModelConfig, Provider
from ..providers import ProviderError, complete_text
from ..schemas import (
    AgentConfig,
    ModelOut,
    ModelTestResult,
    Ok,
    PresetOut,
    ProviderOut,
    RolesConfig,
    RoutingConfig,
    RulesConfig,
    SttConfigIn,
    SttConfigOut,
    TtsConfigIn,
    TtsConfigOut,
)
from ..security import decrypt, encrypt, mask

r = APIRouter()
PRESETS = [
    {"name": "DeepSeek", "kind": "openai", "base_url": "https://api.deepseek.com", "hint": "Models e.g. deepseek-chat, deepseek-reasoner"},
    {"name": "OpenAI", "kind": "openai", "base_url": "https://api.openai.com/v1", "hint": ""},
    {"name": "Anthropic", "kind": "anthropic", "base_url": "https://api.anthropic.com", "hint": ""},
    {"name": "OpenRouter", "kind": "openai", "base_url": "https://openrouter.ai/api/v1", "hint": "Many providers behind one key"},
    {"name": "Groq", "kind": "openai", "base_url": "https://api.groq.com/openai/v1", "hint": ""},
    {"name": "Together", "kind": "openai", "base_url": "https://api.together.xyz/v1", "hint": ""},
    {"name": "Custom OpenAI-compatible", "kind": "openai", "base_url": "", "hint": "Any /chat/completions endpoint"},
]


class ProviderIn(BaseModel):
    name: str = Field(max_length=80)
    kind: Literal["openai", "anthropic"]
    base_url: str = Field(max_length=300)
    api_key: str | None = Field(None, max_length=500)
    enabled: bool = True


class ModelIn(BaseModel):
    provider_id: str
    model_id: str = Field(max_length=200)
    label: str = Field(max_length=100)
    tier: Literal["light", "default", "complex"] = "default"
    context_window: int = 128_000
    price_in: float = 0
    price_out: float = 0
    price_cached: float = 0
    supports_tools: bool = True
    max_output: int = 8192
    params: dict = {}
    enabled: bool = True


def prov_out(p: Provider) -> dict:
    key = decrypt(p.api_key_enc)
    return {"id": p.id, "name": p.name, "kind": p.kind, "base_url": p.base_url, "key_hint": mask(key), "enabled": p.enabled, "key_ok": bool(key) or not p.api_key_enc}


def model_out(m: ModelConfig) -> dict:
    return {c.name: getattr(m, c.name) for c in ModelConfig.__table__.columns}


def _check_url(url: str) -> None:
    if not url.startswith(("https://", "http://")):
        raise HTTPException(422, "base_url must be http(s)")


@r.get("/presets", response_model=list[PresetOut])
async def presets():
    return PRESETS


@r.get("/providers", response_model=list[ProviderOut])
async def list_providers(s: AsyncSession = Depends(get_session)):
    return [prov_out(p) for p in (await s.execute(select(Provider).order_by(Provider.created_at))).scalars()]


@r.post("/providers", response_model=ProviderOut)
async def create_provider(b: ProviderIn, s: AsyncSession = Depends(get_session)):
    _check_url(b.base_url)
    p = Provider(name=b.name, kind=b.kind, base_url=b.base_url.rstrip("/"), api_key_enc=encrypt(b.api_key), enabled=b.enabled)
    s.add(p)
    await s.commit()
    invalidate_provider_key_cache()
    return prov_out(p)


@r.put("/providers/{pid}", response_model=ProviderOut)
async def update_provider(pid: str, b: ProviderIn, s: AsyncSession = Depends(get_session)):
    p = await s.get(Provider, pid)
    if not p:
        raise HTTPException(404)
    _check_url(b.base_url)
    p.name, p.kind, p.base_url, p.enabled = b.name, b.kind, b.base_url.rstrip("/"), b.enabled
    if b.api_key:  # empty = keep current key
        p.api_key_enc = encrypt(b.api_key)
    await s.commit()
    invalidate_provider_key_cache()
    return prov_out(p)


@r.delete("/providers/{pid}", response_model=Ok)
async def delete_provider(pid: str, s: AsyncSession = Depends(get_session)):
    p = await s.get(Provider, pid)
    if p:
        await s.delete(p)
        await s.commit()
        invalidate_provider_key_cache()
    return {"ok": True}


@r.get("/providers/{pid}/remote-models", response_model=list[str], summary="Model ids offered by the provider")
async def remote_models(pid: str, s: AsyncSession = Depends(get_session)):
    p = await s.get(Provider, pid)
    if not p:
        raise HTTPException(404)
    key = decrypt(p.api_key_enc)
    headers = {"x-api-key": key or "", "anthropic-version": "2023-06-01"} if p.kind == "anthropic" else {"Authorization": f"Bearer {key}"}
    url = p.base_url + ("/v1/models" if p.kind == "anthropic" else "/models")
    try:
        async with httpx.AsyncClient(timeout=20) as c:
            res = await c.get(url, headers=headers)
        res.raise_for_status()
        return [m["id"] for m in res.json().get("data", [])][:300]
    except Exception as e:
        raise HTTPException(502, f"could not list models ({type(e).__name__})")


@r.get("/models", response_model=list[ModelOut])
async def list_models(s: AsyncSession = Depends(get_session)):
    return [model_out(m) for m in (await s.execute(select(ModelConfig).order_by(ModelConfig.label))).scalars()]


@r.post("/models", response_model=ModelOut)
async def create_model(b: ModelIn, s: AsyncSession = Depends(get_session)):
    if not await s.get(Provider, b.provider_id):
        raise HTTPException(422, "unknown provider")
    m = ModelConfig(**b.model_dump())
    s.add(m)
    await s.commit()
    roles = await get_setting(s, "roles")
    if not roles.get("chat"):
        await put_setting(s, "roles", {**roles, "chat": m.id})
    return model_out(m)


@r.put("/models/{mid}", response_model=ModelOut)
async def update_model(mid: str, b: ModelIn, s: AsyncSession = Depends(get_session)):
    m = await s.get(ModelConfig, mid)
    if not m:
        raise HTTPException(404)
    for k, v in b.model_dump().items():
        setattr(m, k, v)
    await s.commit()
    return model_out(m)


@r.delete("/models/{mid}", response_model=Ok)
async def delete_model(mid: str, s: AsyncSession = Depends(get_session)):
    m = await s.get(ModelConfig, mid)
    if m:
        await s.delete(m)
        await s.commit()
    return {"ok": True}


@r.post("/models/{mid}/test", response_model=ModelTestResult, summary="Send a tiny request to check the key and model id")
async def test_model(mid: str, s: AsyncSession = Depends(get_session)):
    res = await spec_for(s, mid)
    if not res:
        raise HTTPException(404, "model or provider disabled/missing")
    _, _, spec = res
    spec.max_output = 32
    try:
        text, _ = await complete_text(spec, "Reply with the single word: ok", "ping")
        return {"ok": True, "reply": text[:80]}
    except ProviderError as e:
        return {"ok": False, "error": str(e)[:300]}


# ---- configuration: one typed endpoint per setting (GET returns it, PUT replaces it)
@r.get("/config/rules", response_model=RulesConfig, summary="Autonomy rules")
async def get_rules_cfg(s: AsyncSession = Depends(get_session)):
    return await get_rules(s)


@r.put("/config/rules", response_model=RulesConfig)
async def put_rules_cfg(b: RulesConfig, s: AsyncSession = Depends(get_session)):
    await put_setting(s, "rules", b.model_dump())
    return b


@r.get("/config/agent", response_model=AgentConfig)
async def get_agent_cfg(s: AsyncSession = Depends(get_session)):
    return AgentConfig(**{k: v for k, v in (await get_setting(s, "agent")).items() if k in ("paused", "name", "policy_file")})


@r.put("/config/agent", response_model=AgentConfig, summary="Rename the agent / pause or resume all background work")
async def put_agent_cfg(b: AgentConfig, s: AsyncSession = Depends(get_session)):
    from .. import policy as exec_policy
    if b.policy_file.strip():
        try:
            exec_policy.Policy.from_file(b.policy_file.strip())
        except exec_policy.PolicyError as e:
            raise HTTPException(422, f"invalid policy file: {e}")
    await put_setting(s, "agent", b.model_dump())
    return b


@r.get("/config/roles", response_model=RolesConfig, summary="Which model does which job")
async def get_roles_cfg(s: AsyncSession = Depends(get_session)):
    return RolesConfig(**{k: v for k, v in (await get_setting(s, "roles")).items() if k in RolesConfig.model_fields})


@r.put("/config/roles", response_model=RolesConfig)
async def put_roles_cfg(b: RolesConfig, s: AsyncSession = Depends(get_session)):
    await put_setting(s, "roles", b.model_dump())
    return b


@r.get("/config/routing", response_model=RoutingConfig)
async def get_routing_cfg(s: AsyncSession = Depends(get_session)):
    return RoutingConfig(auto=bool((await get_setting(s, "routing")).get("auto")))


@r.put("/config/routing", response_model=RoutingConfig)
async def put_routing_cfg(b: RoutingConfig, s: AsyncSession = Depends(get_session)):
    await put_setting(s, "routing", b.model_dump())
    return b


@r.get("/config/stt", response_model=SttConfigOut, summary="Speech-to-text settings (key masked)")
async def get_stt_cfg(s: AsyncSession = Depends(get_session)):
    v = await get_setting(s, "stt")
    return SttConfigOut(**{k: x for k, x in v.items() if k in ("provider", "language", "model")}, key_hint=mask(decrypt(v.get("api_key_enc"))))


@r.put("/config/stt", response_model=SttConfigOut)
async def put_stt_cfg(b: SttConfigIn, s: AsyncSession = Depends(get_session)):
    old = await get_setting(s, "stt")
    await put_setting(s, "stt", {"provider": b.provider, "language": b.language, "model": b.model,
                                 "api_key_enc": encrypt(b.api_key) if b.api_key else old.get("api_key_enc")})
    return await get_stt_cfg(s)


@r.get("/config/tts", response_model=TtsConfigOut, summary="Voice-out (calls) settings; keys masked")
async def get_tts_cfg(s: AsyncSession = Depends(get_session)):
    v = await get_setting(s, "tts")
    return TtsConfigOut(key_hints={p: mask(decrypt(k)) for p, k in (v.get("keys") or {}).items() if k}, openai_base=v.get("openai_base", ""),
                        openai_model=v.get("openai_model", ""), elevenlabs_model=v.get("elevenlabs_model", ""))


@r.put("/config/tts", response_model=TtsConfigOut, summary="Set or remove the key of one cloud voice provider")
async def put_tts_cfg(b: TtsConfigIn, s: AsyncSession = Depends(get_session)):
    v = await get_setting(s, "tts")
    keys = dict(v.get("keys") or {})
    if b.api_key is not None:
        if b.api_key.strip():
            keys[b.provider] = encrypt(b.api_key.strip())
        else:
            keys.pop(b.provider, None)
    v = {**v, "keys": keys}
    if b.provider == "openai" and b.openai_base is not None:
        if b.openai_base and not b.openai_base.startswith(("https://", "http://")):
            raise HTTPException(422, "base URL must start with http(s)://")
        v["openai_base"] = b.openai_base.rstrip("/")
    if b.model is not None:
        v[f"{b.provider}_model"] = b.model
    await put_setting(s, "tts", v)
    return await get_tts_cfg(s)
