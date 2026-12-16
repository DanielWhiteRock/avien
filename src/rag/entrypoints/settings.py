"""Every setting has a default: nothing has to be configured to run the server."""

from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(frozen=True, extra="ignore")

    database_url: str = "postgresql://rag:rag@postgres:5432/rag"
    log_dir: Path = Path("/app/logs")
    docs_dir: Path = Path("/docs")
    inbox_dir: Path = Path("/inbox")
    host_inbox_path: str = "./inbox"
    model_dir: Path = Path("/app/models/bge-base-en-v1.5")
    seed_dir: Path = Path("/app/seeds/embeddings")
    search_top_k: int = Field(default=8, ge=1, le=20)
    search_candidates: int = Field(default=50, ge=1, le=500)
    weak_below: float = Field(default=0.0, ge=0, le=1)
    reranker: Literal["none", "cross-encoder"] = "none"
    max_document_bytes: int = Field(default=10_485_760, gt=0)
    embed_threads: int = Field(default=4, ge=1)
    judge_correct_from: float = Field(default=0.9, gt=0, le=1)
