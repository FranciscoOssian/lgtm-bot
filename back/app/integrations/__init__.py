"""Provider-agnostic integration domain.

The application owns Integration / Provider / Connection / Tool semantics. External hubs (the JSON registry + MCP,
Composio, future providers) are adapted behind these interfaces so the agent, routes and UI never depend on a
provider's own vocabulary (sessions, toolkits, meta tools, auth configs...).
"""
from .base import (
    ConnectionProvider,
    ConnectResult,
    IntegrationOffer,
    ProviderStatus,
    ToolDef,
    ToolSummary,
    canonical_key,
    norm_key,
)

__all__ = [
    "ConnectResult",
    "ConnectionProvider",
    "IntegrationOffer",
    "ProviderStatus",
    "ToolDef",
    "ToolSummary",
    "canonical_key",
    "norm_key",
]
