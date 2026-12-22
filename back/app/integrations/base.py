"""Domain types and provider interfaces for integrations.

Nothing here imports a provider SDK or the database models: adapters translate provider payloads into these shapes and
the service layer decides how they are combined, cached, ranked and persisted.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Protocol

_SLUG = re.compile(r"[^a-z0-9]+")

# Explicit aliases for services whose provider slugs differ from the JSON registry id/name. Normalising underscores to
# hyphens already covers most (google_drive ↔ google-drive); add only cases that cannot be derived.
ALIASES: dict[str, str] = {
    "googledrive": "google-drive",
    "google-drive-drivemcp": "google-drive",
    "googledrivedrivemcp": "google-drive",
    "googledocs": "google-docs",
    "googlesheets": "google-sheets",
    "googlecalendar": "google-calendar",
    "gmail": "gmail",
    "microsoftteams": "microsoft-teams",
    "outlook": "outlook",
    "onedrive": "one-drive",
    "notion": "notion",
    "figma": "figma",
    "slack": "slack",
    "github": "github",
    "linear": "linear",
    "canva": "canva",
}


def norm_key(value: str | None) -> str:
    """Stable slug for a provider id/name (lowercase, non-alphanumerics collapsed to '-').
    Keeps names such as 'Google Drive' and slugs such as 'google_drive' comparable."""
    s = _SLUG.sub("-", (value or "").strip().lower()).strip("-")
    return ALIASES.get(s, ALIASES.get(s.replace("-", ""), s)) or "other"


def canonical_key(*values: str | None) -> str:
    """First non-empty value normalised to the canonical integration key."""
    for v in values:
        if v and str(v).strip():
            return norm_key(str(v))
    return "other"


@dataclass
class IntegrationOffer:
    """One integration as offered by one provider (catalog entry / toolkit)."""
    integration_key: str
    name: str
    provider: str                      # catalog provider id: "json" | "composio" | ...
    provider_ref: str                  # provider's own id/slug (registry entry id, toolkit slug)
    connection_provider: str           # how a connection is made: "mcp" | "composio"
    tagline: str = ""
    description: str = ""
    icon: str | None = None
    category: str = "other"
    publisher: str = ""
    official: bool = False
    auth_kind: str = "none"            # none | oauth | api_key | composio_link
    signin: bool = False
    raw: dict = field(default_factory=dict)

    def option(self) -> dict:
        return {
            "provider": self.provider,
            "provider_ref": self.provider_ref,
            "connection_provider": self.connection_provider,
            "name": self.name,
            "auth_kind": self.auth_kind,
            "signin": self.signin,
            "official": self.official,
            "icon": self.icon,
            "category": self.category,
            "tagline": self.tagline,
            "description": self.description,
            "publisher": self.publisher,
        }


@dataclass
class ToolSummary:
    name: str
    description: str = ""


@dataclass
class ToolDef:
    name: str
    description: str = ""
    schema: dict = field(default_factory=lambda: {"type": "object", "properties": {}})
    readonly: bool = False
    external_name: str | None = None

    def public(self) -> dict:
        return {"name": self.name, "description": self.description, "schema": self.schema, "readonly": self.readonly}


@dataclass
class ProviderStatus:
    id: str
    name: str
    configured: bool
    state: str = "ready"               # ready | disabled | unavailable | loading | unset
    detail: str | None = None

    def public(self) -> dict:
        return {"id": self.id, "name": self.name, "configured": self.configured, "state": self.state, "detail": self.detail}


@dataclass
class ConnectResult:
    status: str                        # connected | pending | error
    redirect_url: str | None = None
    pending_id: str | None = None
    error: str | None = None
    metadata: dict = field(default_factory=dict)


class CatalogProvider(Protocol):
    id: str
    name: str

    def configured(self) -> bool: ...
    def status(self) -> ProviderStatus: ...
    async def search(self, query: str, limit: int = 5) -> list[IntegrationOffer]: ...
    async def get(self, ref: str) -> IntegrationOffer | None: ...


class ConnectionProvider(Protocol):
    id: str

    async def search_tools(self, conn: dict, query: str, limit: int) -> list[ToolSummary]: ...
    async def load_tools(self, conn: dict, names: list[str]) -> list[ToolDef]: ...
    async def execute(self, conn: dict, tool: str, args: dict, timeout: float, output_limit: int) -> str: ...


def as_tool_def(raw: Any) -> ToolDef:
    """Defensive conversion of a provider tool payload into our ToolDef."""
    if isinstance(raw, ToolDef):
        return raw
    d = raw if isinstance(raw, dict) else {}
    schema = d.get("schema") or d.get("input_schema") or d.get("input_parameters") or d.get("parameters") or {}
    if not isinstance(schema, dict) or schema.get("type") != "object":
        schema = {"type": "object", "properties": schema.get("properties", {}) if isinstance(schema, dict) else {}}
    schema.setdefault("properties", {})
    return ToolDef(
        name=str(d.get("name") or d.get("slug") or ""),
        description=str(d.get("description") or "")[:600],
        schema=schema,
        readonly=bool(d.get("readonly") or d.get("read_only") or d.get("readOnlyHint")),
        external_name=d.get("external_name") or d.get("slug") or d.get("name"),
    )
