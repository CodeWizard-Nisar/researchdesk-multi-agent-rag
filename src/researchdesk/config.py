from datetime import date
from functools import lru_cache
from typing import Literal

from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

Effort = Literal["low", "medium", "high", "xhigh", "max"]


class Settings(BaseSettings):
    """App settings, read from environment variables or a local .env file."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # --- Corpus ----------------------------------------------------------------------
    corpus_dir: str = "corpus"
    # Target chunk size. Sections longer than this are split at paragraph breaks.
    chunk_max_tokens: int = Field(default=400, ge=100, le=1500)

    # --- Vector store ----------------------------------------------------------------
    # "local": Chroma on disk plus small open models, no account needed.
    # "pinecone": a Pinecone index with hosted embedding and rerank (needs PINECONE_API_KEY).
    vector_store: Literal["local", "pinecone"] = "local"
    search_top_k: int = Field(default=20, ge=1, le=100)
    rerank_top_n: int = Field(default=5, ge=1, le=20)
    # Turn off to keep plain similarity order. On Pinecone this saves rerank requests
    # (the free Starter plan includes 500 a month).
    rerank_enabled: bool = True

    # --- Local store -----------------------------------------------------------------
    chroma_dir: str = ".chroma"
    # Models download here on first use (about 150 MB). Empty means fastembed's default.
    model_cache_dir: str = ".cache/models"
    local_embed_model: str = "BAAI/bge-small-en-v1.5"
    local_rerank_model: str = "Xenova/ms-marco-MiniLM-L-6-v2"

    # --- Pinecone --------------------------------------------------------------------
    pinecone_api_key: SecretStr | None = None
    pinecone_index: str = "researchdesk"
    pinecone_namespace: str = "halvora"
    # The free Starter plan only allows AWS us-east-1.
    pinecone_cloud: str = "aws"
    pinecone_region: str = "us-east-1"
    embed_model: str = "llama-text-embed-v2"
    rerank_model: str = "bge-reranker-v2-m3"

    # --- Agents (Claude Managed Agents) ----------------------------------------------
    # Optional: without it the SDK uses ANTHROPIC_API_KEY from the environment or an `ant auth login` profile.
    anthropic_api_key: SecretStr | None = None
    research_model: str = "claude-opus-5-6"
    research_effort: Effort = "high"
    reviewer_model: str = "claude-sonnet-5-6"
    reviewer_effort: Effort = "medium"
    # Where `researchdesk-agents setup` stores the environment and agent ids it created.
    agents_file: str = ".agents.json"
    # A hard cap on each session's spend at list prices, in US cents.
    session_budget_cents: int = Field(default=200, ge=1)
    turn_timeout_s: float = Field(default=600, gt=0)
    # For the Console links printed after each run; the id of the workspace your API key belongs to.
    anthropic_workspace: str = "default"

    # --- Internal API over MCP -------------------------------------------------------
    mcp_url: str = "http://127.0.0.1:8101/mcp"
    # "Today" for the agents. Set it to the same HALVORA_AS_OF the internal API uses, if you pin that.
    as_of: date | None = Field(default=None, validation_alias=AliasChoices("HALVORA_AS_OF", "AS_OF"))

    # --- Web API ---------------------------------------------------------------------
    api_host: str = "127.0.0.1"
    api_port: int = 8200
    # Optional. When set, every /api request except /api/health needs `Authorization: Bearer <token>`.
    api_token: SecretStr | None = None
    # Comma-separated origins allowed to call the API from a browser (the React dev server by default).
    cors_origins: str = "http://localhost:5173"
    # Each question is saved here as JSON, with its progress events.
    runs_dir: str = "runs"
    # Questions answered at the same time; the rest wait their turn, up to max_queued_runs.
    max_concurrent_runs: int = Field(default=2, ge=1, le=20)
    max_queued_runs: int = Field(default=10, ge=0, le=1000)

    def today(self) -> date:
        return self.as_of or date.today()

    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
