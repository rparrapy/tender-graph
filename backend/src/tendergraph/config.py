"""Application configuration from environment variables (PRD section 15)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(REPO_ROOT / ".env", ".env"), extra="ignore")

    app_env: str = "development"
    data_dir: Path = REPO_ROOT / "data"
    relate_db_path: Path = REPO_ROOT / "data" / "demo" / "tendergraph.rl"
    sessions_dir: Path | None = None
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    # LLM. "xai" reads XAI_API_KEY; "openai" reads LLM_API_KEY (any OpenAI-compatible base URL);
    # "test" is Pydantic AI's offline TestModel; "" disables AI features.
    llm_provider: str = "xai"
    llm_model: str = "grok-4.20-0309-non-reasoning"
    llm_api_key: str = Field(default="", repr=False)
    llm_base_url: str = ""
    xai_api_key: str = Field(default="", repr=False)

    # Embeddings. "fastembed" runs a local ONNX model; "openai" calls any OpenAI-compatible API.
    embedding_provider: str = "fastembed"
    embedding_model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    embedding_api_key: str = Field(default="", repr=False)
    embedding_base_url: str = ""
    embedding_dimensions: int = 384

    ocds_publisher: str = "paraguay_dncp"
    ocds_start_year: int = 2024
    ocds_end_year: int = 2026

    document_download_concurrency: int = 4
    document_max_bytes: int = 25_000_000

    max_graph_nodes: int = 150
    max_graph_edges: int = 300

    internal_ingestion_token: str = Field(default="", repr=False)
    api_internal_url: str = "http://127.0.0.1:8000/api/v1"
    prefect_ui_url: str = "http://localhost:4200"

    @field_validator("data_dir", "relate_db_path", "sessions_dir")
    @classmethod
    def _from_repo_root(cls, v: Path | None) -> Path | None:
        """Relative paths (as in .env.example) mean the repository root, wherever the API is started from."""
        return v if v is None or v.is_absolute() else REPO_ROOT / v

    @property
    def session_path(self) -> Path:
        return self.sessions_dir or self.data_dir / "sessions"


@lru_cache
def get_settings() -> Settings:
    return Settings()
