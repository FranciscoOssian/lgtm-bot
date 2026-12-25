"""The public API contract. Every route declares one of these as `response_model`; `docs/api/openapi.v1.json` is generated from them
(`python scripts/export_openapi.py`) and the front-end generates its TypeScript types from that snapshot. Change a shape here ⇒ regenerate the
snapshot ⇒ the front-end diff shows exactly what to adapt. JSON is snake_case; timestamps are ISO-8601 strings; ids are opaque strings."""
from typing import Annotated, Any, Literal, Union

from pydantic import BaseModel, Field, TypeAdapter


class Ok(BaseModel):
    ok: bool = True


class Accepted(BaseModel):
    accepted: bool


# ----------------------------------------------------------------- conversations & messages
class Todo(BaseModel):
    content: str
    status: Literal["pending", "in_progress", "completed"]


class ConversationOut(BaseModel):
    id: str
    title: str
    kind: Literal["main", "chat", "task", "draft"] = Field(description="main = the single continuous thread; chat = a channel; task = a scheduled run's trace; draft = a throw-away chat that only creates or edits tasks (hidden from lists, deleted when closed)")
    pinned: bool
    model_config_id: str | None
    updated_at: str
    todos: list[Todo] = []


class ToolCallOut(BaseModel):
    id: str
    name: str
    args: dict[str, Any] = {}
    result: str | None = None
    is_error: bool | None = None
    status: str | None = None
    duration_ms: int | None = None


class AttachmentRef(BaseModel):
    name: str | None = None


class MessageUsage(BaseModel):
    input: int = 0
    output: int = 0
    cached: int = 0
    cost: float = 0
    duration_ms: int = 0
    stop: str | None = Field(None, description="Set on the last message of a run that ended without a final answer: max_iterations, timeout, token_budget, cancelled, error, or no_reply (finished with no text)")
    stop_detail: str | None = Field(None, description="The provider or internal error message, when stop is error")


class MessageOut(BaseModel):
    id: str
    role: Literal["user", "assistant"]
    text: str
    reasoning: str = ""
    tool_calls: list[ToolCallOut] = []
    attachments: list[AttachmentRef] = []
    usage: MessageUsage | None = None
    model: str | None = Field(None, description="Label of the model that wrote it; the literal 'background' marks messages the agent posted on its own (scheduled work, follow-ups)")
    created_at: str


class ConversationDetail(ConversationOut):
    summary: str = ""
    messages: list[MessageOut]
    active_run_id: str | None = None


class RunStarted(BaseModel):
    run_id: str


class MainThread(BaseModel):
    id: str


# ----------------------------------------------------------------- providers, models, config
class ProviderOut(BaseModel):
    id: str
    name: str
    kind: Literal["openai", "anthropic"]
    base_url: str
    key_hint: str = Field(description="Masked key (••••1234). The real key is never returned.")
    enabled: bool
    key_ok: bool = Field(True, description="False when a key is stored but cannot be read: it was saved with a different SECRET_KEY. Enter it again.")


class PresetOut(BaseModel):
    name: str
    kind: Literal["openai", "anthropic"]
    base_url: str
    hint: str = ""


class ModelOut(BaseModel):
    id: str
    provider_id: str
    model_id: str
    label: str
    tier: Literal["light", "default", "complex"]
    context_window: int
    price_in: float = Field(description="USD per 1M input tokens")
    price_out: float
    price_cached: float
    supports_tools: bool
    max_output: int
    params: dict[str, Any] = {}
    enabled: bool


class ModelTestResult(BaseModel):
    ok: bool
    reply: str | None = None
    error: str | None = None


RuleValue = Literal["allow", "ask", "block"]


class RulesConfig(BaseModel):
    """Global autonomy rules. allow = do it, ask = approval (in the chat, or in the Inbox for unattended runs), block = never (tool hidden)."""
    files_read: RuleValue = "allow"
    files_write: RuleValue = "ask"
    commands: RuleValue = "ask"
    web: RuleValue = "allow"
    connectors_read: RuleValue = "allow"
    connectors_write: RuleValue = "ask"
    schedule: RuleValue = "allow"


class AgentConfig(BaseModel):
    paused: bool = False
    name: str = Field("", max_length=40)
    policy_file: str = Field("", max_length=500, description="Path to a declarative execution policy file (prefix_rule DSL, see app/policy.py). Empty = the bundled policy (back/app/policy/execpolicy.py).")


class RolesConfig(BaseModel):
    chat: str | None = None
    reasoning: str | None = None
    extraction: str | None = None
    summarization: str | None = None
    embedding: str | None = None


class RoutingConfig(BaseModel):
    auto: bool = False


class SttConfigOut(BaseModel):
    provider: Literal["deepgram", "whisper"] = "deepgram"
    language: str = "pt-BR"
    model: str = "nova-3"
    key_hint: str = ""


class SttConfigIn(BaseModel):
    provider: Literal["deepgram", "whisper"] = "deepgram"
    language: str = Field("pt-BR", max_length=12)
    model: str = Field("nova-3", max_length=40)
    api_key: str | None = Field(None, description="Omit to keep the stored key")


class TtsConfigOut(BaseModel):
    key_hints: dict[str, str] = Field(default_factory=dict, description="Masked key per cloud provider (openai, elevenlabs, deepgram)")
    openai_base: str = Field("", description="Base URL for an OpenAI-compatible speech endpoint; empty = api.openai.com")
    openai_model: str = ""
    elevenlabs_model: str = ""


class TtsConfigIn(BaseModel):
    provider: Literal["openai", "elevenlabs", "deepgram"]
    api_key: str | None = Field(None, max_length=400, description="Omit to keep the stored key; empty string removes it")
    openai_base: str | None = Field(None, max_length=200)
    model: str | None = Field(None, max_length=60)


class TtsIn(BaseModel):
    text: str = Field(min_length=1, max_length=600)
    provider: Literal["kokoro", "openai", "elevenlabs", "deepgram"]
    voice: str | None = Field(None, max_length=80)
    lang: str = Field("en", max_length=12)


class SttEngineStatus(BaseModel):
    ready: bool = Field(description="True when this engine can be used right now")
    detail: str = Field("", description="Short reason when not ready (e.g. 'no API key', 'faster-whisper is not installed')")


class SttStatus(BaseModel):
    deepgram: SttEngineStatus
    whisper: SttEngineStatus


class TtsStatus(BaseModel):
    kokoro: SttEngineStatus
    openai: SttEngineStatus
    elevenlabs: SttEngineStatus
    deepgram: SttEngineStatus


class TtsVoices(BaseModel):
    voices: list[str]


class SttTicket(BaseModel):
    ticket: str = Field(description="Single-use, 60 s. Pass as ?ticket= to WS /ws/stt")


# ----------------------------------------------------------------- memory
class MemoryOut(BaseModel):
    id: str
    kind: str
    text: str
    project: str | None
    source: str
    embedded: bool
    invalidated: bool
    created_at: str
    score: float | None = Field(None, description="Only present on search results")


class Reembedded(BaseModel):
    embedded: int


# ----------------------------------------------------------------- tasks
TriggerType = Literal["manual", "once", "cron", "interval", "event", "condition"]


class TaskOut(BaseModel):
    id: str
    title: str
    prompt: str
    trigger_type: TriggerType
    cron: str | None
    interval_seconds: int | None
    run_at: str | None
    next_run_at: str | None
    enabled: bool
    status: Literal["pending", "running", "completed", "failed", "paused", "cancelled"]
    timezone: str
    deliver: Literal["inbox", "main"]
    max_iterations: int
    token_budget: int
    model_config_id: str | None
    failures: int
    last_run_at: str | None
    created_at: str
    webhook_path: str | None = Field(None, description="Only for trigger_type=event. Relative to the backend root; contains the secret token")


class TaskRunOut(BaseModel):
    id: str
    status: str = Field(description="running | waiting_for_approval | completed | failed | cancelled")
    output: str
    error: str | None
    conversation_id: str | None
    usage: dict[str, Any] = {}
    started_at: str
    finished_at: str | None


class Started(BaseModel):
    started: bool


# ----------------------------------------------------------------- activity, usage, notifications
class EventOut(BaseModel):
    id: int
    ts: str
    scope_type: str
    scope_id: str | None
    type: str
    payload: dict[str, Any] = {}


class UsageByModel(BaseModel):
    provider: str
    model: str
    purpose: str
    calls: int
    input: int
    output: int
    cached: int
    cost: float
    avg_ms: int


class UsageByDay(BaseModel):
    day: str
    tokens: int
    cost: float


class UsageRecent(BaseModel):
    ts: str
    model: str
    purpose: str
    input: int
    output: int
    cached: int
    cost: float
    duration_ms: int


class UsageSummary(BaseModel):
    by_model: list[UsageByModel]
    by_day: list[UsageByDay]
    recent: list[UsageRecent]


class NotificationOut(BaseModel):
    id: str
    ts: str
    title: str
    body: str
    link: str | None
    read: bool


# ----------------------------------------------------------------- web push
class PushConfigOut(BaseModel):
    enabled: bool = Field(description="True when VAPID keys are configured on the server")
    public_key: str = Field("", description="VAPID public key for PushManager.subscribe (base64url). Never the private key.")
    devices: int = Field(0, description="Active subscriptions stored on the server")
    subscribed: bool = Field(False, description="True when the subscription identified by the `endpoint` query parameter is registered and active on the server (this device)")


class PushUnsubscribeIn(BaseModel):
    endpoint: str = Field(max_length=2000, description="The browser's push endpoint (subscription.toJSON().endpoint) to remove")


class PushSubscribeIn(BaseModel):
    endpoint: str = Field(max_length=2000)
    keys: dict[str, str] = Field(description="p256dh and auth keys from PushSubscription.getKey()")
    label: str = Field("", max_length=80, description="Device label shown in Settings")
    user_agent: str = Field("", max_length=300)
    origin: str = Field(min_length=1, max_length=300, description="App origin that created this subscription (window.location.origin)")
    device_id: str = Field("", max_length=80, description="Stable id for this browser profile, so a rotated endpoint replaces its old row")


class PushSubscribeOut(BaseModel):
    id: str
    label: str
    created_at: str
    last_seen_at: str


class PushTestResult(BaseModel):
    sent: int = Field(0, description="Subscriptions that accepted the message")
    failed: int = Field(0, description="Subscriptions that rejected it")
    removed: int = Field(0, description="Subscriptions deactivated because the push service said they are gone (404/410)")
    errors: list[str] = []


# ----------------------------------------------------------------- MCP connectors
class RegistryPublisher(BaseModel):
    name: str
    url: str | None = None


class RegistryConnect(BaseModel):
    transport: Literal["http", "sse", "stdio"]
    url: str | None = None
    url_template: str | None = Field(None, description="Regex the user's own URL must match, when the server has no fixed URL")
    auth: Literal["none", "oauth", "api_key"]
    oauth_registration: Literal["dynamic", "client_required"] | None = None
    headers: list[str] = Field([], description="HTTP headers the user fills in (api_key)")
    setup: str | None = Field(None, description="One paragraph to read before connecting")
    made_for: str | None = Field(None, description="'claude' = endpoint built for another client; it may refuse this app")
    command: str | None = None
    args: list[str] = []


class RegistryLinks(BaseModel):
    docs: str | None = None
    support: str | None = None
    privacy: str | None = None


class RegistryEntry(BaseModel):
    """UNTRUSTED third-party metadata from the connector registry file (docs/registry.md). Show as plain text only."""
    id: str
    name: str
    tagline: str
    description: str
    icon: str | None = None
    publisher: RegistryPublisher
    official: bool = Field(description="Run by the company that makes the product, on its own domain")
    verified: str | None = None
    category: str
    tools: list[str]
    links: RegistryLinks
    connect: RegistryConnect
    installed: str | None = Field(None, description="Status of the installed server made from this entry, if any")


class RegistryCategory(BaseModel):
    id: str
    label: str
    count: int


class RegistryList(BaseModel):
    state: Literal["ready", "loading", "unavailable", "unset"] = Field(description="unset = no registry URL configured")
    detail: str | None = Field(None, description="Why the last download failed (the list shown, if any, is the previous one)")
    total: int = Field(description="Entries matching the query/category (before the limit)")
    categories: list[RegistryCategory]
    popular: list[RegistryEntry] = Field([], description="Featured entries, only when browsing without a query")
    items: list[RegistryEntry]


class RegistrySourceConfig(BaseModel):
    url: str
    source: Literal["ui", "env"] = Field(description="saved in the app, or REGISTRY_URL")
    state: Literal["ready", "loading", "unavailable", "unset"]
    detail: str | None = None
    entries: int
    updated_at: str | None = Field(None, description="When this list was downloaded (ISO)")


class RegistryConfig(BaseModel):
    sources: list[RegistrySourceConfig]
    env_url: str | None = Field(None, description="REGISTRY_URL, if set")
    state: Literal["ready", "loading", "unavailable", "unset"]
    detail: str | None = None
    entries: int
    updated_at: str | None = Field(None, description="When the most recent list was downloaded (ISO)")


class RegistryConfigIn(BaseModel):
    urls: list[str] | None = Field(None, max_length=20, description="https URLs of registry.json files; empty/null = fall back to REGISTRY_URL")


class McpToolInfo(BaseModel):
    name: str
    description: str
    readonly: bool = False


class McpServerOut(BaseModel):
    id: str
    slug: str
    name: str
    description: str
    transport: Literal["stdio", "http", "composio"]
    command: str | None
    args: list[str]
    url: str | None
    env_keys: list[str] = Field(description="Names only; values are encrypted and never returned")
    enabled: bool
    status: Literal["configured", "connected", "disconnected", "error"]
    last_error: str | None
    tools: list[McpToolInfo]
    tool_policy: dict[str, Literal["allow", "ask", "deny"]]
    catalog_id: str | None
    provider: Literal["mcp", "composio"] = Field("mcp", description="Connection provider: mcp (JSON registry or custom server) or composio")
    integration_key: str | None = Field(None, description="Canonical service key shared across providers (e.g. notion)")
    tools_count: int = Field(0, description="Known tool count (for lazy/dynamic providers) or length of tools")
    signin: Literal["none", "signed_in", "needed"] = Field("none", description="none = no sign-in; needed = sign in (again) before connecting")
    signin_client: Literal["dynamic", "manual"] | None = Field(None, description="How this app is registered with the service")
    provider_ref: str | None = Field(None, description="Provider's own reference for this connection (JSON registry id or Composio toolkit slug)")
    icon: str | None = Field(None, description="Icon URL from the catalog/provider, when known")
    category: str | None = Field(None, description="Catalog category, when known")


class IntegrationProviderOut(BaseModel):
    id: str
    name: str
    configured: bool
    state: Literal["ready", "disabled", "unavailable", "loading", "unset"]
    detail: str | None = None


class IntegrationOptionOut(BaseModel):
    provider: str
    provider_ref: str
    connection_provider: str
    name: str
    auth_kind: str
    signin: bool
    official: bool
    installed: str | None = Field(None, description="Status of the connection for this provider option, if any")
    icon: str | None = Field(None, description="Icon URL supplied by this provider (may differ from the grouped card icon)")
    category: str = Field("other", description="Category supplied by this provider")
    tagline: str = Field("", description="Short line supplied by this provider")
    description: str = Field("", description="Full description supplied by this provider")
    publisher: str = Field("", description="Publisher supplied by this provider")


class IntegrationItem(BaseModel):
    integration_key: str
    name: str
    tagline: str = ""
    description: str = ""
    icon: str | None = None
    category: str = "other"
    publisher: str = ""
    official: bool = False
    provider: str = Field(description="Catalog provider that supplied the primary option (json, composio...)")
    provider_ref: str
    connection_provider: str
    auth_kind: str
    signin: bool = False
    providers: list[IntegrationOptionOut] = []
    installed: str | None = None


class IntegrationSearchOut(BaseModel):
    items: list[IntegrationItem]
    providers: list[IntegrationProviderOut]
    categories: list[RegistryCategory] = []


class IntegrationResolveOut(BaseModel):
    items: list[IntegrationItem]


class IntegrationConnectIn(BaseModel):
    provider: str = Field(max_length=40)
    provider_ref: str = Field(max_length=200)
    redirect_uri: str | None = Field(None, max_length=300, description="<this app's origin>/oauth/callback for hosted Connect Links")
    name: str | None = Field(None, max_length=80)
    description: str | None = Field(None, max_length=300)


class IntegrationConnectOut(BaseModel):
    status: Literal["connected", "pending", "error"]
    connection: McpServerOut | None = None
    redirect_url: str | None = None
    pending_id: str | None = None
    error: str | None = None


class IntegrationFinishIn(BaseModel):
    pending_id: str = Field(max_length=200)


class OAuthStartIn(BaseModel):
    redirect_uri: str = Field(max_length=300, description="<this app's origin>/oauth/callback; the origin must be one of FRONTEND_ORIGINS")
    client_id: str | None = Field(None, max_length=300, description="Your own OAuth client, for services without dynamic registration")
    client_secret: str | None = Field(None, max_length=500)
    scope: str | None = Field(None, max_length=500)


class OAuthStartOut(BaseModel):
    url: str = Field(description="Send the browser here to sign in")


class OAuthFinishIn(BaseModel):
    state: str = Field(max_length=200)
    code: str | None = Field(None, max_length=4000)
    error: str | None = Field(None, max_length=200, description="What the service sent back instead of a code (e.g. access_denied)")


# ----------------------------------------------------------------- home / inbox / files
class AgentTool(BaseModel):
    name: str
    args: dict[str, Any] = {}


class AgentOut(BaseModel):
    id: str
    root_id: str = Field(description="Conversation the user sees: the drawer the agent lives in")
    parent_id: str
    depth: int
    title: str
    status: Literal["running", "done", "failed", "cancelled"]
    shape: int = Field(description="Stable index the client maps to a mascot shape")
    created_at: str
    finished_at: str | None
    tool: AgentTool | None = Field(None, description="The call in progress, or the latest one")
    todos_done: int
    todos_total: int
    tokens: int = Field(description="New (not cached) input plus output tokens")
    needs_you: bool = Field(description="It is waiting for the user's approval")
    idle: bool = Field(description="Running but between runs: waiting for its own agents")
    told_at: str | None = Field(None, description="Last message its parent sent it")
    asked_at: str | None = Field(None, description="Last side question answered about it")


class AgentStep(BaseModel):
    id: str
    kind: Literal["tool", "message", "report"]
    text: str
    name: str | None
    args: dict[str, Any] = {}
    state: Literal["run", "ok", "err"]


class AgentDetail(AgentOut):
    goal: str
    steps: list[AgentStep]


class PendingApproval(BaseModel):
    id: str = Field(description="call id; use with POST /runs/{run_id}/approvals/{id}")
    run_id: str
    conversation_id: str
    name: str
    args: str = Field(description="JSON text, truncated")
    unattended: bool
    ts: float = Field(description="Unix seconds")
    title: str
    where: str = Field(description="App route that opens the conversation")
    reason: str | None = Field(None, description="Why the approval is needed (e.g. the execution policy rule's justification)")


class RunningNow(BaseModel):
    run_id: str
    conversation_id: str
    headless: bool
    title: str


class UpcomingTask(BaseModel):
    id: str
    title: str
    next_run_at: str
    trigger_type: TriggerType


class BriefLatest(BaseModel):
    text: str
    at: str


class BriefState(BaseModel):
    enabled: bool
    id: str | None
    latest: BriefLatest | None


class HomeUpdate(BaseModel):
    id: str
    ts: str
    title: str
    body: str
    link: str | None
    read: bool


class HomeOut(BaseModel):
    paused: bool
    main_id: str
    running: list[RunningNow]
    pending_approvals: int
    unread: int
    upcoming: list[UpcomingTask]
    brief: BriefState
    updates: list[HomeUpdate]
    keys_unreadable: int = Field(0, description="Providers whose stored key cannot be decrypted (SECRET_KEY changed since it was saved)")


class FileEntry(BaseModel):
    path: str
    dir: bool
    size: int
    mtime: float


class FileContent(BaseModel):
    path: str
    size: int
    binary: bool
    truncated: bool = False
    text: str


# ----------------------------------------------------------------- SSE: GET /runs/{run_id}/stream  (text/event-stream, one JSON object per `data:` line)
class _Ev(BaseModel):
    i: int | None = Field(None, description="Sequence number; resume with ?from=<i+1>")


class RunStart(_Ev):
    type: Literal["run_start"]
    run_id: str
    model: str
    routing: dict[str, Any]


class MemoryRetrieval(_Ev):
    type: Literal["memory_retrieval"]
    count: int


class AssistantStart(_Ev):
    type: Literal["assistant_start"]
    message_id: str
    model: str


class TextDelta(_Ev):
    type: Literal["text_delta"]
    delta: str


class ReasoningDelta(_Ev):
    type: Literal["reasoning_delta"]
    delta: str


class ToolCallEv(_Ev):
    type: Literal["tool_call"]
    id: str
    name: str
    args: dict[str, Any]


class ApprovalRequest(_Ev):
    type: Literal["approval_request"]
    id: str
    name: str
    args: dict[str, Any]
    access: str
    reason: str | None = Field(None, description="Why the approval is needed (e.g. the execution policy rule's justification)")


class QuestionRequest(_Ev):
    type: Literal["question_request"]
    id: str
    question: str
    options: list[str]


class ToolResult(_Ev):
    type: Literal["tool_result"]
    id: str
    result: str
    is_error: bool
    duration_ms: int


class UsageEv(_Ev):
    type: Literal["usage"]
    message_id: str
    input: int
    output: int
    cached: int
    cost: float
    duration_ms: int


class TodoUpdate(_Ev):
    type: Literal["todo_update"]
    todos: list[Todo]


class WorkspaceChanged(_Ev):
    type: Literal["workspace_changed"]


class ErrorEv(_Ev):
    type: Literal["error"]
    message: str


class RunUsage(BaseModel):
    input: int = 0
    output: int = 0
    cost: float = 0
    calls: int = 0


class CallEnd(_Ev):
    type: Literal["call_end"]
    reason: str = ""


class Compact(_Ev):
    type: Literal["compact"]
    status: Literal["started", "done", "failed"]
    trigger: str = "budget"
    folded: int = 0
    kept: int = 0
    tokens_before: int = 0
    tokens_after: int = 0
    error: str | None = None


class Done(_Ev):
    type: Literal["done"]
    stop_reason: Literal["completed", "cancelled", "error", "max_iterations", "timeout", "budget"] | str
    usage: RunUsage


RunEvent = Annotated[Union[RunStart, MemoryRetrieval, AssistantStart, TextDelta, ReasoningDelta, ToolCallEv, ApprovalRequest, QuestionRequest,
                           ToolResult, UsageEv, TodoUpdate, WorkspaceChanged, ErrorEv, CallEnd, Compact, Done], Field(discriminator="type")]
RUN_EVENT_ADAPTER = TypeAdapter(RunEvent)
