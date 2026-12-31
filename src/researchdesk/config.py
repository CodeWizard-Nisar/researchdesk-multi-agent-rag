from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """App settings, read from environment variables or a local .env file."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # --- Corpus ----------------------------------------------------------------------
    corpus_dir: str = "corpus"
    # Target chunk size. Sections longer than this are split at paragraph breaks.
    chunk_max_tokens: int = Field(default=400, ge=100, le=1500)

    # --- Pinecone --------------------------------------------------------------------
    pinecone_api_key: SecretStr | None = None
    pinecone_index: str = "researchdesk"
    pinecone_namespace: str = "halvora"
    # The free Starter plan only allows AWS us-east-1.
    pinecone_cloud: str = "aws"
    pinecone_region: str = "us-east-1"
    embed_model: str = "llama-text-embed-v2"
    rerank_model: str = "bge-reranker-v2-m3"
    # The Starter plan includes 500 rerank requests a month. Turn this off during development
    # to save them; results then keep Pinecone's similarity order.
    rerank_enabled: bool = True
    search_top_k: int = Field(default=20, ge=1, le=100)
    rerank_top_n: int = Field(default=5, ge=1, le=20)


@lru_cache
def get_settings() -> Settings:
    return Settings()
