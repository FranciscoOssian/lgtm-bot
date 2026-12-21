"""Tiny OpenAI-compatible fake used for local verification (no real API keys needed)."""
import json

from fastapi import FastAPI, Request
from fastapi.responses import StreamingResponse

app = FastAPI()


def chunk(delta=None, finish=None, usage=None):
    d = {"choices": [{"index": 0, "delta": delta or {}, "finish_reason": finish}]}
    if usage:
        d["usage"] = usage
    return f"data: {json.dumps(d)}\n\n"


@app.post("/chat/completions")
async def chat(req: Request):
    body = await req.json()
    msgs = body["messages"]
    last = msgs[-1]
    names = [t["function"]["name"] for t in body.get("tools", [])]

    def gen():
        usage = {"prompt_tokens": 120, "completion_tokens": 30, "prompt_cache_hit_tokens": 20}
        if last["role"] == "tool":
            content = last["content"] if isinstance(last["content"], str) else ""
            fail_calls = sum(1 for m in msgs if m.get("role") == "tool" and "does-not-exist.txt" in str(m.get("content", "")))
            if "TOOL:fail" in json.dumps(msgs) and "already failed" not in content and fail_calls < 3:
                yield chunk({"tool_calls": [{"index": 0, "id": f"call_f{fail_calls}", "function": {"name": "read_file", "arguments": '{"path": "does-not-exist.txt"}'}}]})
                yield chunk(finish="tool_calls", usage=usage)
                yield "data: [DONE]\n\n"
                return
            yield chunk({"reasoning_content": "thinking about the result. "})
            yield chunk({"content": f"Tool said: {last['content'][:60]}"})
            yield chunk(finish="stop", usage=usage)
            return
        text = last["content"] if isinstance(last["content"], str) else ""
        if "TOOL:list" in text and "list_dir" in names:
            yield chunk({"content": "Listing. "})
            yield chunk({"tool_calls": [{"index": 0, "id": "call_1", "function": {"name": "list_dir", "arguments": '{"pa'}}]})
            yield chunk({"tool_calls": [{"index": 0, "function": {"arguments": 'th": "."}'}}]})
            yield chunk(finish="tool_calls", usage=usage)
        elif "TOOL:fail" in text:
            # the same failing call three times in one run: the repeat-failure hook must stop the third one
            yield chunk({"tool_calls": [{"index": 0, "id": "call_f", "function": {"name": "read_file", "arguments": '{"path": "does-not-exist.txt"}'}}]})
            yield chunk(finish="tool_calls", usage=usage)
        elif "TOOL:bash" in text:
            yield chunk({"tool_calls": [{"index": 0, "id": "call_2", "function": {"name": "bash", "arguments": '{"command": "echo hello-from-bash"}'}}]})
            yield chunk(finish="tool_calls", usage=usage)
        elif "TOOL:escape" in text:
            yield chunk({"tool_calls": [{"index": 0, "id": "call_3", "function": {"name": "read_file", "arguments": '{"path": "../../etc/passwd"}'}}]})
            yield chunk(finish="tool_calls", usage=usage)
        elif "TOOL:ask" in text:
            yield chunk({"tool_calls": [{"index": 0, "id": "call_5", "function": {"name": "ask_user", "arguments": '{"question": "Which one?", "options": ["A", "B"]}'}}]})
            yield chunk(finish="tool_calls", usage=usage)
        elif "TOOL:followup" in text:
            yield chunk({"tool_calls": [{"index": 0, "id": "call_6", "function": {"name": "follow_up", "arguments": '{"in_minutes": 30, "note": "check on x"}'}}]})
            yield chunk(finish="tool_calls", usage=usage)
        elif "TOOL:write" in text:
            yield chunk({"tool_calls": [{"index": 0, "id": "call_7", "function": {"name": "write_file", "arguments": '{"path": "notes/a.txt", "content": "hello file"}'}}]})
            yield chunk(finish="tool_calls", usage=usage)
        elif "TOOL:search" in text:
            yield chunk({"tool_calls": [{"index": 0, "id": "call_8", "function": {"name": "web_search", "arguments": '{"query": "python asyncio", "limit": 3}'}}]})
            yield chunk(finish="tool_calls", usage=usage)
        elif "TOOL:spill" in text:
            args = json.dumps({"command": "for i in $(seq 1 5000); do echo SPILLLINE; done"})
            yield chunk({"tool_calls": [{"index": 0, "id": "call_9", "function": {"name": "bash", "arguments": args}}]})
            yield chunk(finish="tool_calls", usage=usage)
        elif "TOOL:policy" in text:
            yield chunk({"tool_calls": [{"index": 0, "id": "call_p", "function": {"name": "bash", "arguments": '{"command": "rm -rf /"}'}}]})
            yield chunk(finish="tool_calls", usage=usage)
        elif "TOOL:mcpsearch" in text and "mcp_search_tools" in names:
            yield chunk({"tool_calls": [{"index": 0, "id": "call_s", "function": {"name": "mcp_search_tools", "arguments": '{"query": "issue"}'}}]})
            yield chunk(finish="tool_calls", usage=usage)
        elif "TOOL:mem" in text:
            yield chunk({"tool_calls": [{"index": 0, "id": "call_4", "function": {"name": "save_memory", "arguments": '{"text": "User prefers dark mode and uses Python", "kind": "profile"}'}}]})
            yield chunk(finish="tool_calls", usage=usage)
        else:
            for w in ["Hello ", "from ", "the ", "fake ", "model."]:
                yield chunk({"content": w})
            yield chunk(finish="stop", usage=usage)
        yield "data: [DONE]\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream")
