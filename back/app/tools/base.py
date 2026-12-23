from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable


class ToolError(Exception):
    """Error whose message is safe/useful to show the model."""


def truncate(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit] + f"\n…[truncated {len(text) - limit} chars]"


@dataclass
class ToolContext:
    conversation_id: str
    workspace: Path
    emit: Callable[[dict], Awaitable[None]]
    headless: bool = False
    task_run_id: str | None = None
    output_limit: int = 20_000
    tool_timeout: int = 60
    mcp_servers: dict[str, dict] = field(default_factory=dict)  # slug -> snapshot
    active_tools: dict[str, None] = field(default_factory=dict)  # ordered set of mcp__server__tool names the model activated
    tool_defs: dict[str, dict] = field(default_factory=dict)  # full name -> activated tool definition (schema/readonly/external_name)
    used_tools: set = field(default_factory=set)  # mcp__ names called by the model in this run (never evicted by the cap)
    tz: str = "UTC"
    read: dict[str, str] = field(default_factory=dict)  # resolved path -> sha256 of the content the model has read (read-before-edit)
    depth: int = 0
    root_id: str = ""
    model_id: str = ""
    kind: str = "chat"
    agent_integrations: list[str] = field(default_factory=list)


# access: read (inspects), internal (agent bookkeeping: memory/todos/notify), write (changes files/state), exec (runs code / external side effects)
@dataclass
class Tool:
    name: str
    description: str
    schema: dict
    handler: Callable[[dict, ToolContext], Awaitable[str]]
    access: str = "read"
    source: str = "builtin"
    policy: str | None = None  # explicit per-tool override: allow|ask|deny (MCP)

    def public(self) -> dict:
        return {"name": self.name, "description": self.description, "schema": self.schema}


def obj(props: dict[str, Any], required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": props, "required": required or [], "additionalProperties": False}
