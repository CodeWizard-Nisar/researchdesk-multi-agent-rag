from datetime import date
from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

# services/internal-api/src/halvora_api/config.py -> repo root
REPO_ROOT = Path(__file__).resolve().parents[4]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Product list and tier table, generated from the same source as the document corpus.
    company_json: Path = REPO_ROOT / "data" / "company.json"
    # "Today" for the fake data. Orders and promotions are placed relative to it. Empty means the real today.
    halvora_as_of: date | None = None
    # Seed for the generated customers and orders, so every run sees the same records.
    halvora_seed: int = 7

    api_host: str = "127.0.0.1"
    api_port: int = 8100
    # Optional bearer token for the REST API. The MCP server sends it when set.
    internal_api_token: SecretStr | None = None

    # Where the MCP server finds the REST API.
    internal_api_url: str = "http://127.0.0.1:8100"
    internal_api_timeout_s: float = 10.0

    mcp_host: str = "127.0.0.1"
    mcp_port: int = 8101
    # Comma-separated Host headers the MCP endpoint accepts when it is not on localhost, e.g. "mcp:8101".
    mcp_allowed_hosts: str = ""

    def as_of(self) -> date:
        return self.halvora_as_of or date.today()

    def allowed_hosts(self) -> list[str]:
        return [h.strip() for h in self.mcp_allowed_hosts.split(",") if h.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
