from functools import lru_cache
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from .workspace import DEFAULT, current


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = "postgresql+asyncpg://agent:agent@127.0.0.1:5432/agent"
    secret_key: str = "change-me"
    api_key: str = "change-me"
    frontend_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    workspace_dir: str = "./workspace"  # files of the first Workspace
    workspaces_dir: str = "./workspaces"  # one folder per additional Workspace; must not be inside workspace_dir
    embedded_worker: bool = True
    # harness defaults (overridable per run / per task)
    max_iterations: int = 60
    run_timeout_s: int = 3600
    run_token_budget: int = 400_000
    history_token_budget: int = 24_000
    tool_timeout_s: int = 60
    tool_output_limit: int = 20_000
    # subagents: tunable limits. The agent caps count RUNNING agents only; the budget restarts at each user message.
    max_agent_depth: int = 2
    max_concurrent_agents: int = 4
    agent_tree_token_budget: int = 1_500_000
    # integration providers (catalog/connection hubs): comma-separated, default json + composio
    integration_providers: str = "json,composio"
    composio_api_key: str = ""
    # web push (VAPID). Empty keys = push disabled; setup.sh generates them.
    vapid_private_key: str = ""
    vapid_public_key: str = ""
    vapid_subject: str = "mailto:admin@localhost"

    @field_validator("database_url")
    @classmethod
    def _normalize_db_url(cls, v: str) -> str:
        """Accept the URL exactly as Neon/Supabase/etc. show it (postgres://…?sslmode=require) and adapt it for asyncpg."""
        u = urlsplit(v.strip())
        scheme = "postgresql+asyncpg" if u.scheme in ("postgres", "postgresql") else u.scheme
        q = []
        for k, val in parse_qsl(u.query):
            if k == "sslmode":
                q.append(("ssl", val))
            elif k in ("channel_binding", "options", "application_name"):
                continue  # unsupported by asyncpg as URL parameters
            else:
                q.append((k, val))
        return urlunsplit((scheme, u.netloc, u.path, urlencode(q), ""))

    @property
    def origins(self) -> list[str]:
        return [o.strip() for o in self.frontend_origins.split(",") if o.strip()]

    @property
    def workspace(self) -> Path:
        """Folder of the active Workspace."""
        ws_id = current()
        root = Path(self.workspace_dir) if ws_id == DEFAULT else Path(self.workspaces_dir) / ws_id
        p = root.expanduser().resolve()
        p.mkdir(parents=True, exist_ok=True)
        return p


@lru_cache
def get_settings() -> Settings:
    return Settings()
