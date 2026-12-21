import json
import time

import httpx

B = "http://127.0.0.1:8000/api"
H = {"X-API-Key": "testkey"}
c = httpx.Client(base_url=B, headers=H, timeout=60)


def run_chat(cid, text, approve=None, answer=None):
    r = c.post(f"/conversations/{cid}/messages", json={"text": text, "tz": "America/Fortaleza"})
    r.raise_for_status()
    rid = r.json()["run_id"]
    evs = []
    with httpx.stream("GET", f"{B}/runs/{rid}/stream", headers=H, timeout=60) as s:
        for line in s.iter_lines():
            if line.startswith("data:"):
                ev = json.loads(line[5:])
                evs.append(ev)
                if ev["type"] == "approval_request" and approve:
                    c.post(f"/runs/{rid}/approvals/{ev['id']}", json={"decision": approve})
                if ev["type"] == "question_request" and answer:
                    c.post(f"/runs/{rid}/answers/{ev['id']}", json={"answer": answer})
                if ev["type"] == "done":
                    break
    return evs


def wait_run(tid, status="completed", tries=40):
    for _ in range(tries):
        time.sleep(1)
        runs = c.get(f"/tasks/{tid}/runs").json()
        if runs and runs[0]["status"] == status:
            return runs
    raise AssertionError(f"task never reached {status}: {runs}")


assert httpx.get("http://127.0.0.1:8000/api/conversations").status_code == 401
assert httpx.get("http://127.0.0.1:8000/api/openapi.json").status_code == 401  # the contract is behind the key too
assert "securitySchemes" in httpx.get("http://127.0.0.1:8000/api/openapi.json", headers={"X-API-Key": "testkey"}).json()["components"]
p = c.post("/providers", json={"name": "fake", "kind": "openai", "base_url": "http://127.0.0.1:9101", "api_key": "sk-secret-1234"}).json()
assert p["key_hint"] == "\u2022\u2022\u2022\u20221234" and "api_key" not in p
m = c.post("/models", json={"provider_id": p["id"], "model_id": "fake-1", "label": "Fake", "price_in": 1, "price_out": 2}).json()
assert c.post(f"/models/{m['id']}/test").json()["ok"]
main_id = c.get("/main").json()["id"]
assert c.get("/main").json()["id"] == main_id
assert main_id not in [x["id"] for x in c.get("/conversations").json()]  # main thread is not listed as a channel
conv = c.post("/conversations", json={"title": "Project X"}).json()

evs = run_chat(conv["id"], "hi there")
txt = "".join(e.get("delta", "") for e in evs if e["type"] == "text_delta")
assert txt == "Hello from the fake model.", txt
done = [e for e in evs if e["type"] == "done"][0]
assert done["stop_reason"] == "completed" and done["usage"]["input"] == 120, done
print("1 stream ok")

evs = run_chat(conv["id"], "TOOL:list please")
assert {"tool_call", "tool_result", "reasoning_delta"} <= {e["type"] for e in evs}
print("2 read tool + reasoning ok")

evs = run_chat(conv["id"], "TOOL:bash run", approve="allow")
res = [e for e in evs if e["type"] == "tool_result"][0]
assert "hello-from-bash" in res["result"] and "approval_request" in [e["type"] for e in evs]
print("3 default rule 'ask' -> approval allow ok")

evs = run_chat(conv["id"], "TOOL:bash again", approve="deny")
res = [e for e in evs if e["type"] == "tool_result"][0]
assert res["is_error"] and "denied" in res["result"]
print("4 deny ok")

evs = run_chat(conv["id"], "TOOL:bash always", approve="allow_session")
assert "hello-from-bash" in [e for e in evs if e["type"] == "tool_result"][0]["result"]
evs = run_chat(conv["id"], "TOOL:bash second time", approve="allow")
assert [e for e in evs if e["type"]].count and "approval_request" in [e["type"] for e in evs], "allow_session on bash must not unlock later commands"
print("4b allow_session does not unlock exec ok")

# issue #3: the declarative execution policy denies a forbidden command before any approval is asked
evs = run_chat(conv["id"], "TOOL:policy rm")
res = [e for e in evs if e["type"] == "tool_result"][0]
assert res["is_error"] and "execution policy" in res["result"] and "filesystem root" in res["result"], res
assert "approval_request" not in [e["type"] for e in evs], "a forbidden command never reaches the approval flow"
print("4c execution policy forbidden ok")

# issue #3: the repeat-failure hook denies a third identical failing call in the same run
evs = run_chat(conv["id"], "TOOL:fail missing")
results = [e for e in evs if e["type"] == "tool_result"]
assert len(results) == 3 and results[0]["is_error"] and results[1]["is_error"], results
assert results[2]["is_error"] and "already failed 2 times" in results[2]["result"], results
print("4d repeat-failure hook ok")

c.put("/config/rules", json={"commands": "block"})
evs = run_chat(conv["id"], "TOOL:bash blocked")
assert "approval_request" not in [e["type"] for e in evs]
assert "unknown tool" in [e for e in evs if e["type"] == "tool_result"][0]["result"]
c.put("/config/rules", json={"commands": "allow"})
evs = run_chat(conv["id"], "TOOL:bash auto")
assert "approval_request" not in [e["type"] for e in evs] and "hello-from-bash" in [e for e in evs if e["type"] == "tool_result"][0]["result"]
c.put("/config/rules", json={"commands": "ask", "files_write": "allow"})
print("5 rules block/allow/ask ok")

c.put("/config/rules", json={"commands": "ask", "web": "allow"})
evs = run_chat(conv["id"], "TOOL:search jobs")
res = [e for e in evs if e["type"] == "tool_result"][0]
assert not res["is_error"] and "Results for 'python asyncio'" in res["result"], res
print("5b web_search tool ok (no approval needed for web rule=allow)")

c.put("/config/rules", json={"commands": "allow"})
evs = run_chat(conv["id"], "TOOL:spill big")
res = [e for e in evs if e["type"] == "tool_result"][0]
assert not res["is_error"] and "full output saved to .out/" in res["result"], res["result"][:300]
c.put("/config/rules", json={"commands": "ask", "files_write": "allow"})
print("5c big tool output spilled to workspace/.out ok")

evs = run_chat(conv["id"], "TOOL:escape")
res = [e for e in evs if e["type"] == "tool_result"][0]
assert res["is_error"] and "outside the workspace" in res["result"], res
print("6 path traversal blocked ok")

evs = run_chat(conv["id"], "TOOL:mem now")
mems = c.get("/memories", params={"q": "dark mode python", "mode": "keyword"}).json()
assert mems and "dark mode" in mems[0]["text"]
print("7 save + keyword memory ok")

evs = run_chat(conv["id"], "TOOL:ask something", answer="B")
res = [e for e in evs if e["type"] == "tool_result"][0]
assert "question_request" in [e["type"] for e in evs] and "User answered: B" in res["result"], res
print("8 ask_user ok")

evs = run_chat(conv["id"], "TOOL:write a file")
assert "workspace_changed" in [e["type"] for e in evs]
fl = c.get("/files").json()
assert any(f["path"] == "notes/a.txt" for f in fl)
assert c.get("/files/content", params={"path": "notes/a.txt"}).json()["text"] == "hello file"
assert c.get("/files/content", params={"path": "../../etc/passwd"}).status_code == 400
assert c.get("/files/download", params={"path": "notes/a.txt"}).content == b"hello file"
print("9 workspace files list/preview/download + traversal ok")

evs = run_chat(conv["id"], "TOOL:followup later")
assert any(t["title"].startswith("Follow-up:") for t in c.get("/tasks").json())
print("10 follow_up tool ok")

full = c.get(f"/conversations/{conv['id']}").json()
n_before = len(full["messages"])
r = c.post(f"/conversations/{conv['id']}/regenerate").json()
with httpx.stream("GET", f"{B}/runs/{r['run_id']}/stream", headers=H, timeout=60) as s:
    for line in s.iter_lines():
        if '"type": "done"' in line:
            break
assert len(c.get(f"/conversations/{conv['id']}").json()["messages"]) <= n_before + 1
print("11 regenerate ok")

# unattended run that needs approval -> shows up in the Inbox, finishes after approval, result lands in the main thread
t = c.post("/tasks", json={"title": "bg", "prompt": "TOOL:bash do it", "trigger_type": "manual", "deliver": "main", "timezone": "America/Fortaleza"}).json()
c.post(f"/tasks/{t['id']}/run")
pend = []
for _ in range(30):
    time.sleep(1)
    pend = c.get("/approvals").json()
    if pend:
        break
assert pend and pend[0]["unattended"] and pend[0]["name"] == "bash", pend
assert c.get("/home").json()["pending_approvals"] == 1
c.post(f"/runs/{pend[0]['run_id']}/approvals/{pend[0]['id']}", json={"decision": "allow"})
runs = wait_run(t["id"])
main_msgs = c.get(f"/conversations/{main_id}").json()["messages"]
assert any("bg" in m["text"] and m["model"] == "background" for m in main_msgs), main_msgs
print("12 unattended approval inbox + delivery to main thread ok")

b = c.post("/brief", json={"enabled": True, "timezone": "America/Fortaleza", "hour": 8, "minute": 30}).json()
assert b["cron"] == "30 8 * * *" and b["next_run_at"]
nxt = b["next_run_at"]
assert nxt[11:16] == "11:30", nxt  # 08:30 in UTC-3 == 11:30 UTC
assert c.get("/home").json()["brief"]["enabled"]
c.put("/config/agent", json={"paused": True})
assert c.get("/home").json()["paused"]
c.put("/config/agent", json={"paused": False})
print("13 morning brief + timezone + pause ok")

t2 = c.post("/tasks", json={"title": "soon", "prompt": "say hi", "trigger_type": "once", "run_at": "2000-01-01T00:00:00Z"}).json()
wait_run(t2["id"])
print("14 scheduler picked due task ok")

# issue #3: tool discovery (layer 1 search; nothing is activated by a search). The compaction checkpoint is covered by
# the unit tests (tests/test_hooks.py) because it needs a configured summarization model role.
evs = run_chat(conv["id"], "TOOL:mcpsearch issue")
res = [e for e in evs if e["type"] == "tool_result"][0]
assert not res["is_error"], res
print("15 tool discovery search without connected servers ok")

u = c.get("/usage/summary").json()
assert u["by_model"] and c.get("/events").json()
print("ALL OK")
