"""Provider adapters. Neutral message format in, normalized stream events out.

Neutral messages:
  {"role":"user","text":str}
  {"role":"assistant","text":str,"tool_calls":[{"id","name","args":dict,"result":str|None,"is_error":bool}]}
Stream events (dicts): text | reasoning | tool_call | usage | stop
"""
import asyncio
import json
from dataclasses import dataclass, field
from typing import Any, AsyncIterator

import httpx

NO_RESULT = "[no result: the run was interrupted before this tool finished]"


class ProviderError(Exception):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


@dataclass
class ProviderSpec:
    kind: str
    base_url: str
    api_key: str | None
    model_id: str
    max_output: int = 8192
    params: dict = field(default_factory=dict)


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=httpx.Timeout(connect=15, read=120, write=30, pool=15))


def _clean_err(resp_text: str, key: str | None) -> str:
    t = resp_text[:600]
    return t.replace(key, "***") if key else t


async def _post_stream(spec: ProviderSpec, url: str, headers: dict, body: dict) -> AsyncIterator[str]:
    """POST and yield SSE data payload lines. Retries 429/5xx/network before the first byte."""
    last: Exception | None = None
    for attempt in range(3):
        try:
            async with _client() as c:
                async with c.stream("POST", url, headers=headers, json=body) as r:
                    if r.status_code >= 400:
                        text = (await r.aread()).decode("utf-8", "replace")
                        if r.status_code in (429, 500, 502, 503, 529) and attempt < 2:
                            last = ProviderError(f"HTTP {r.status_code}", r.status_code)
                            await asyncio.sleep(1.5 * (attempt + 1))
                            continue
                        raise ProviderError(f"{r.status_code}: {_clean_err(text, spec.api_key)}", r.status_code)
                    async for line in r.aiter_lines():
                        if line.startswith("data:"):
                            yield line[5:].strip()
                    return
        except (httpx.ConnectError, httpx.ReadTimeout, httpx.RemoteProtocolError) as e:
            last = ProviderError(f"network error: {type(e).__name__}")
            if attempt == 2:
                raise last
            await asyncio.sleep(1.5 * (attempt + 1))
    if last:
        raise last


def system_text(system: "str | list[dict] | None") -> str:
    """The harness passes system as blocks [{"text","cache"}]: a cache-stable first block plus volatile ones.
    Providers that have no prompt cache see the joined text."""
    if isinstance(system, str):
        return system
    return "\n".join(b.get("text", "") for b in system or [] if b.get("text"))


# ---------------------------------------------------------------- OpenAI-compatible
def _oa_messages(system: "str | list[dict]", messages: list[dict]) -> list[dict]:
    out: list[dict] = [{"role": "system", "content": system_text(system)}]
    for m in messages:
        if m["role"] == "user":
            out.append({"role": "user", "content": m["text"]})
        else:
            calls = m.get("tool_calls") or []
            msg: dict[str, Any] = {"role": "assistant", "content": m.get("text") or None}
            if calls:
                msg["tool_calls"] = [
                    {"id": c["id"], "type": "function", "function": {"name": c["name"], "arguments": json.dumps(c.get("args") or {})}}
                    for c in calls
                ]
            elif not msg["content"]:
                msg["content"] = ""
            out.append(msg)
            for c in calls:
                out.append({"role": "tool", "tool_call_id": c["id"], "content": c.get("result") or NO_RESULT})
    return out


async def _openai_stream(spec: ProviderSpec, system, messages, tools) -> AsyncIterator[dict]:
    body: dict[str, Any] = {
        "model": spec.model_id,
        "messages": _oa_messages(system, messages),
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    if tools:
        body["tools"] = [{"type": "function", "function": {"name": t["name"], "description": t["description"], "parameters": t["schema"]}} for t in tools]
    if "temperature" in spec.params:
        body["temperature"] = spec.params["temperature"]
    body.update(spec.params.get("extra_body", {}))
    headers = {"Content-Type": "application/json"}
    if spec.api_key:
        headers["Authorization"] = f"Bearer {spec.api_key}"
    acc: dict[int, dict] = {}
    finish = None
    async for data in _post_stream(spec, spec.base_url.rstrip("/") + "/chat/completions", headers, body):
        if data == "[DONE]":
            break
        try:
            ch = json.loads(data)
        except json.JSONDecodeError:
            continue
        if ch.get("usage"):
            u = ch["usage"]
            cached = (u.get("prompt_tokens_details") or {}).get("cached_tokens") or u.get("prompt_cache_hit_tokens") or 0
            yield {"type": "usage", "input": u.get("prompt_tokens", 0), "output": u.get("completion_tokens", 0), "cached": cached}
        for choice in ch.get("choices") or []:
            d = choice.get("delta") or {}
            if d.get("content"):
                yield {"type": "text", "delta": d["content"]}
            rc = d.get("reasoning_content") or d.get("reasoning")
            if rc:
                yield {"type": "reasoning", "delta": rc}
            for tc in d.get("tool_calls") or []:
                slot = acc.setdefault(tc.get("index", 0), {"id": "", "name": "", "args": ""})
                if tc.get("id"):
                    slot["id"] = tc["id"]
                fn = tc.get("function") or {}
                if fn.get("name"):
                    slot["name"] += fn["name"]
                if fn.get("arguments"):
                    slot["args"] += fn["arguments"]
            if choice.get("finish_reason"):
                finish = choice["finish_reason"]
    for i in sorted(acc):
        s = acc[i]
        try:
            args = json.loads(s["args"] or "{}")
        except json.JSONDecodeError:
            args = {"_invalid_json": s["args"][:500]}
        yield {"type": "tool_call", "id": s["id"] or f"call_{i}", "name": s["name"], "args": args}
    yield {"type": "stop", "reason": finish or "stop"}


# ---------------------------------------------------------------- Anthropic
def _an_system(system) -> list[dict]:
    blocks = [{"type": "text", "text": system}] if isinstance(system, str) else [
        {"type": "text", "text": b["text"], **({"cache_control": {"type": "ephemeral"}} if b.get("cache") else {})}
        for b in (system or []) if b.get("text")]
    return blocks or [{"type": "text", "text": ""}]


def _an_messages(messages: list[dict]) -> list[dict]:
    out: list[dict] = []
    for m in messages:
        if m["role"] == "user":
            out.append({"role": "user", "content": m["text"]})
            continue
        blocks: list[dict] = []
        if m.get("text"):
            blocks.append({"type": "text", "text": m["text"]})
        calls = m.get("tool_calls") or []
        for c in calls:
            blocks.append({"type": "tool_use", "id": c["id"], "name": c["name"], "input": c.get("args") or {}})
        if not blocks:
            blocks.append({"type": "text", "text": "(no output)"})
        out.append({"role": "assistant", "content": blocks})
        if calls:
            out.append({"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": c["id"], "content": c.get("result") or NO_RESULT, "is_error": bool(c.get("is_error"))}
                for c in calls
            ]})
    return out


def _an_with_history_cache(an: list[dict]) -> list[dict]:
    """Second cache breakpoint on the last message: the next tool iteration re-sends the same history and only the new
    tool result is uncached. Without this every loop iteration pays full price for the whole history."""
    if not an:
        return an
    last = an[-1]
    content = last.get("content")
    if isinstance(content, str):
        if content:
            last["content"] = [{"type": "text", "text": content, "cache_control": {"type": "ephemeral"}}]
    elif isinstance(content, list) and content and isinstance(content[-1], dict) and content[-1].get("type") in ("text", "tool_result"):
        content[-1] = {**content[-1], "cache_control": {"type": "ephemeral"}}
    return an


async def _anthropic_stream(spec: ProviderSpec, system, messages, tools) -> AsyncIterator[dict]:
    body: dict[str, Any] = {
        "model": spec.model_id,
        "max_tokens": spec.max_output,
        "stream": True,
        "system": _an_system(system),
        "messages": _an_with_history_cache(_an_messages(messages)),
    }
    if tools:
        body["tools"] = [{"name": t["name"], "description": t["description"], "input_schema": t["schema"]} for t in tools]
    if "temperature" in spec.params:
        body["temperature"] = spec.params["temperature"]
    body.update(spec.params.get("extra_body", {}))
    headers = {"x-api-key": spec.api_key or "", "anthropic-version": "2023-06-01", "content-type": "application/json"}
    blocks: dict[int, dict] = {}
    usage_in = usage_cached = usage_out = 0
    stop = None
    async for data in _post_stream(spec, spec.base_url.rstrip("/") + "/v1/messages", headers, body):
        try:
            ev = json.loads(data)
        except json.JSONDecodeError:
            continue
        t = ev.get("type")
        if t == "message_start":
            u = ev["message"].get("usage", {})
            usage_cached = u.get("cache_read_input_tokens", 0) or 0
            usage_in = (u.get("input_tokens", 0) or 0) + usage_cached + (u.get("cache_creation_input_tokens", 0) or 0)
            usage_out = u.get("output_tokens", 0) or 0
        elif t == "content_block_start":
            cb = ev["content_block"]
            blocks[ev["index"]] = {"type": cb["type"], "id": cb.get("id"), "name": cb.get("name"), "json": ""}
        elif t == "content_block_delta":
            d = ev["delta"]
            if d["type"] == "text_delta":
                yield {"type": "text", "delta": d["text"]}
            elif d["type"] == "thinking_delta":
                yield {"type": "reasoning", "delta": d["thinking"]}
            elif d["type"] == "input_json_delta":
                blocks[ev["index"]]["json"] += d["partial_json"]
        elif t == "content_block_stop":
            b = blocks.get(ev["index"])
            if b and b["type"] == "tool_use":
                try:
                    args = json.loads(b["json"] or "{}")
                except json.JSONDecodeError:
                    args = {"_invalid_json": b["json"][:500]}
                yield {"type": "tool_call", "id": b["id"], "name": b["name"], "args": args}
        elif t == "message_delta":
            stop = ev.get("delta", {}).get("stop_reason") or stop
            usage_out = ev.get("usage", {}).get("output_tokens", usage_out)
        elif t == "error":
            raise ProviderError(str(ev.get("error", ev))[:500])
    yield {"type": "usage", "input": usage_in, "output": usage_out, "cached": usage_cached}
    yield {"type": "stop", "reason": stop or "end_turn"}


# ---------------------------------------------------------------- public API
async def stream_chat(spec: ProviderSpec, system: "str | list[dict]", messages: list[dict], tools: list[dict]) -> AsyncIterator[dict]:
    fn = _anthropic_stream if spec.kind == "anthropic" else _openai_stream
    async for ev in fn(spec, system, messages, tools):
        yield ev


async def complete_text(spec: ProviderSpec, system: str, prompt: str) -> tuple[str, dict]:
    text, usage = "", {"input": 0, "output": 0, "cached": 0}
    async for ev in stream_chat(spec, system, [{"role": "user", "text": prompt}], []):
        if ev["type"] == "text":
            text += ev["delta"]
        elif ev["type"] == "usage":
            usage = ev
    return text, usage


async def embed_texts(spec: ProviderSpec, texts: list[str]) -> list[list[float]]:
    if spec.kind != "openai":
        raise ProviderError("embeddings require an OpenAI-compatible provider")
    headers = {"Content-Type": "application/json"}
    if spec.api_key:
        headers["Authorization"] = f"Bearer {spec.api_key}"
    async with _client() as c:
        r = await c.post(spec.base_url.rstrip("/") + "/embeddings", headers=headers, json={"model": spec.model_id, "input": texts})
    if r.status_code >= 400:
        raise ProviderError(f"{r.status_code}: {_clean_err(r.text, spec.api_key)}", r.status_code)
    data = sorted(r.json()["data"], key=lambda d: d["index"])
    return [d["embedding"] for d in data]
