import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Identity,
    Integer,
    String,
    Text,
    cast,
)
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import UserDefinedType

from .db import Base
from .workspace import current as current_workspace


def uid() -> str:
    return uuid.uuid4().hex


def now() -> datetime:
    return datetime.now(timezone.utc)


TS = DateTime(timezone=True)


class Workspace(Base):
    __tablename__ = "workspaces"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=uid)
    name: Mapped[str] = mapped_column(String)
    created_at: Mapped[datetime] = mapped_column(TS, default=now)


def workspace_column() -> Mapped[str]:
    return mapped_column(String, default=current_workspace, server_default="default", index=True)


class Setting(Base):
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String, primary_key=True)
    value: Mapped[dict] = mapped_column(JSON, default=dict)


class Provider(Base):
    __tablename__ = "providers"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=uid)
    name: Mapped[str] = mapped_column(String)
    kind: Mapped[str] = mapped_column(String)  # openai | anthropic
    base_url: Mapped[str] = mapped_column(String)
    api_key_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(TS, default=now)


class ModelConfig(Base):
    __tablename__ = "model_configs"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=uid)
    provider_id: Mapped[str] = mapped_column(ForeignKey("providers.id", ondelete="CASCADE"))
    model_id: Mapped[str] = mapped_column(String)
    label: Mapped[str] = mapped_column(String)
    tier: Mapped[str] = mapped_column(String, default="default")  # light | default | complex
    context_window: Mapped[int] = mapped_column(Integer, default=128_000)
    price_in: Mapped[float] = mapped_column(Float, default=0)  # USD per 1M tokens
    price_out: Mapped[float] = mapped_column(Float, default=0)
    price_cached: Mapped[float] = mapped_column(Float, default=0)
    supports_tools: Mapped[bool] = mapped_column(Boolean, default=True)
    max_output: Mapped[int] = mapped_column(Integer, default=8192)
    params: Mapped[dict] = mapped_column(JSON, default=dict)  # temperature, etc.
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)


class Conversation(Base):
    __tablename__ = "conversations"
    workspace_id: Mapped[str] = workspace_column()
    id: Mapped[str] = mapped_column(String, primary_key=True, default=uid)
    title: Mapped[str] = mapped_column(String, default="New chat")
    kind: Mapped[str] = mapped_column(String, default="chat")  # main | chat (channel) | task | draft | agent
    parent_id: Mapped[str | None] = mapped_column(String, nullable=True)
    root_id: Mapped[str | None] = mapped_column(String, nullable=True)
    depth: Mapped[int] = mapped_column(Integer, default=0)
    agent_status: Mapped[str | None] = mapped_column(String, nullable=True)  # running | done | failed | cancelled
    agent_config: Mapped[dict] = mapped_column(JSON, default=dict)
    summary: Mapped[str] = mapped_column(Text, default="")
    summary_upto_seq: Mapped[int] = mapped_column(BigInteger, default=0)
    todos: Mapped[list] = mapped_column(JSON, default=list)
    active_tools: Mapped[dict] = mapped_column(JSON, default=dict)
    model_config_id: Mapped[str | None] = mapped_column(String, nullable=True)
    permission_mode: Mapped[str] = mapped_column(String, default="ask")  # plan|ask|accept_edits|auto
    pinned: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(TS, default=now)
    updated_at: Mapped[datetime] = mapped_column(TS, default=now, onupdate=now)


class Message(Base):
    __tablename__ = "messages"
    seq: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    id: Mapped[str] = mapped_column(String, unique=True, default=uid)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String)  # user | assistant
    text: Mapped[str] = mapped_column(Text, default="")
    reasoning: Mapped[str] = mapped_column(Text, default="")
    tool_calls: Mapped[list] = mapped_column(JSON, default=list)  # [{id,name,args,result,is_error,status}]
    attachments: Mapped[list] = mapped_column(JSON, default=list)
    usage: Mapped[dict] = mapped_column(JSON, default=dict)
    model_label: Mapped[str] = mapped_column(String, default="")
    created_at: Mapped[datetime] = mapped_column(TS, default=now)


class AgentMessage(Base):
    __tablename__ = "agent_messages"
    seq: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    id: Mapped[str] = mapped_column(String, unique=True, default=uid)
    to_id: Mapped[str] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), index=True)
    from_id: Mapped[str | None] = mapped_column(String, nullable=True)
    kind: Mapped[str] = mapped_column(String, default="info")  # info | question
    reply_to: Mapped[str | None] = mapped_column(String, nullable=True)
    text: Mapped[str] = mapped_column(Text, default="")
    attachments: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(TS, default=now)
    delivered_at: Mapped[datetime | None] = mapped_column(TS, nullable=True)


class Vector(UserDefinedType):
    """PostgreSQL pgvector `vector` column without the pgvector Python package (unconstrained dimensions)."""
    cache_ok = True

    def get_col_spec(self, **kw):
        return "vector"

    def bind_processor(self, dialect):
        def process(value):
            if value is None or isinstance(value, str):
                return value
            return "[" + ",".join(repr(float(x)) for x in value) + "]"
        return process

    def result_processor(self, dialect, coltype):
        def process(value):
            if value is None or isinstance(value, list):
                return value
            if isinstance(value, str):
                body = value.strip()
                if body.startswith("[") and body.endswith("]"):
                    body = body[1:-1]
                return [float(x) for x in body.split(",") if x.strip()]
            return [float(x) for x in value]
        return process

    def bind_expression(self, bindvalue):
        return cast(bindvalue, self)


class Memory(Base):
    __tablename__ = "memories"
    workspace_id: Mapped[str] = workspace_column()
    id: Mapped[str] = mapped_column(String, primary_key=True, default=uid)
    kind: Mapped[str] = mapped_column(String, default="semantic")  # profile|episodic|semantic|project|procedural
    text: Mapped[str] = mapped_column(Text)
    project: Mapped[str | None] = mapped_column(String, nullable=True)
    source: Mapped[str] = mapped_column(String, default="agent")  # agent | user | extraction
    embedding: Mapped[list[float] | None] = mapped_column(Vector(), nullable=True)
    embedding_model: Mapped[str | None] = mapped_column(String, nullable=True)
    invalidated_at: Mapped[datetime | None] = mapped_column(TS, nullable=True)
    created_at: Mapped[datetime] = mapped_column(TS, default=now)
    updated_at: Mapped[datetime] = mapped_column(TS, default=now, onupdate=now)


class Task(Base):
    __tablename__ = "tasks"
    workspace_id: Mapped[str] = workspace_column()
    id: Mapped[str] = mapped_column(String, primary_key=True, default=uid)
    title: Mapped[str] = mapped_column(String)
    prompt: Mapped[str] = mapped_column(Text)
    trigger_type: Mapped[str] = mapped_column(String, default="manual")  # manual|once|cron|interval|event|condition
    cron: Mapped[str | None] = mapped_column(String, nullable=True)
    interval_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    run_at: Mapped[datetime | None] = mapped_column(TS, nullable=True)
    next_run_at: Mapped[datetime | None] = mapped_column(TS, nullable=True, index=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    status: Mapped[str] = mapped_column(String, default="pending")  # pending|running|completed|failed|paused|cancelled
    permission_mode: Mapped[str] = mapped_column(String, default="plan")  # legacy, unused (autonomy rules are global)
    timezone: Mapped[str] = mapped_column(String, default="UTC")
    deliver: Mapped[str] = mapped_column(String, default="inbox")  # inbox | main (post the result into the main thread)
    max_iterations: Mapped[int] = mapped_column(Integer, default=15)
    token_budget: Mapped[int] = mapped_column(Integer, default=400_000)  # new (uncached) tokens + output; see agent.call_model
    model_config_id: Mapped[str | None] = mapped_column(String, nullable=True)
    hook_token: Mapped[str] = mapped_column(String, default=lambda: uuid.uuid4().hex)
    failures: Mapped[int] = mapped_column(Integer, default=0)
    last_run_at: Mapped[datetime | None] = mapped_column(TS, nullable=True)
    created_at: Mapped[datetime] = mapped_column(TS, default=now)


class TaskRun(Base):
    __tablename__ = "task_runs"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=uid)
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), index=True)
    conversation_id: Mapped[str | None] = mapped_column(String, nullable=True)
    status: Mapped[str] = mapped_column(String, default="running")
    output: Mapped[str] = mapped_column(Text, default="")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    usage: Mapped[dict] = mapped_column(JSON, default=dict)
    started_at: Mapped[datetime] = mapped_column(TS, default=now)
    finished_at: Mapped[datetime | None] = mapped_column(TS, nullable=True)


class McpServer(Base):
    __tablename__ = "mcp_servers"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=uid)
    slug: Mapped[str] = mapped_column(String, unique=True)
    name: Mapped[str] = mapped_column(String)
    description: Mapped[str] = mapped_column(Text, default="")
    transport: Mapped[str] = mapped_column(String)  # stdio | http
    command: Mapped[str | None] = mapped_column(String, nullable=True)
    args: Mapped[list] = mapped_column(JSON, default=list)
    url: Mapped[str | None] = mapped_column(String, nullable=True)
    env_enc: Mapped[str | None] = mapped_column(Text, nullable=True)  # encrypted JSON (env vars or headers)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String, default="configured")  # configured|connected|disconnected|error
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    tools_cache: Mapped[list] = mapped_column(JSON, default=list)
    tool_policy: Mapped[dict] = mapped_column(JSON, default=dict)  # tool -> allow|ask|deny
    catalog_id: Mapped[str | None] = mapped_column(String, nullable=True)
    provider: Mapped[str] = mapped_column(String, default="mcp")  # mcp | composio
    integration_key: Mapped[str | None] = mapped_column(String, nullable=True)  # canonical service key across providers
    provider_ref: Mapped[dict] = mapped_column(JSON, default=dict)  # provider-specific reference/metadata (e.g. toolkit, account id)
    created_at: Mapped[datetime] = mapped_column(TS, default=now)


class McpOAuth(Base):
    """Sign-in state of one remote MCP server: endpoints, OAuth client and tokens, all in one encrypted JSON (app/oauth.py)."""
    __tablename__ = "mcp_oauth"
    server_id: Mapped[str] = mapped_column(String, primary_key=True)
    data_enc: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(TS, default=now, onupdate=now)


class Event(Base):
    __tablename__ = "events"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    ts: Mapped[datetime] = mapped_column(TS, default=now, index=True)
    scope_type: Mapped[str] = mapped_column(String, default="conversation")
    scope_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    type: Mapped[str] = mapped_column(String)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)


class Usage(Base):
    __tablename__ = "usage"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    ts: Mapped[datetime] = mapped_column(TS, default=now, index=True)
    provider: Mapped[str] = mapped_column(String)
    model: Mapped[str] = mapped_column(String)
    purpose: Mapped[str] = mapped_column(String, default="chat")  # chat|extraction|summary|embedding
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cached_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost: Mapped[float] = mapped_column(Float, default=0)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    conversation_id: Mapped[str | None] = mapped_column(String, nullable=True)
    task_run_id: Mapped[str | None] = mapped_column(String, nullable=True)


class Notification(Base):
    __tablename__ = "notifications"
    workspace_id: Mapped[str] = workspace_column()
    id: Mapped[str] = mapped_column(String, primary_key=True, default=uid)
    ts: Mapped[datetime] = mapped_column(TS, default=now)
    title: Mapped[str] = mapped_column(String)
    body: Mapped[str] = mapped_column(Text, default="")
    link: Mapped[str | None] = mapped_column(String, nullable=True)
    read: Mapped[bool] = mapped_column(Boolean, default=False)


class PushSubscription(Base):
    """A browser/device Web Push subscription. Keys are public (p256dh/auth) and never returned by the API.
    `origin` is the app origin that created it (subscriptions are origin-scoped and stale ones from an old
    deployment address must not be counted or pushed to); `device_id` is a stable per-browser-profile id so a
    rotated endpoint replaces the old row; `vapid_key` ties it to the application server key it was made for."""
    __tablename__ = "push_subscriptions"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=uid)
    endpoint: Mapped[str] = mapped_column(Text, unique=True)
    p256dh: Mapped[str] = mapped_column(String)
    auth: Mapped[str] = mapped_column(String)
    label: Mapped[str] = mapped_column(String, default="")
    user_agent: Mapped[str] = mapped_column(String, default="")
    origin: Mapped[str] = mapped_column(String, default="")
    device_id: Mapped[str | None] = mapped_column(String, nullable=True)
    vapid_key: Mapped[str] = mapped_column(String, default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(TS, default=now)
    last_seen_at: Mapped[datetime] = mapped_column(TS, default=now)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
