from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(PROJECT_ROOT / ".env.local", PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "商品知识库智能问答"
    app_env: Literal["development", "test", "production"] = "development"
    host: str = "127.0.0.1"
    port: int = 8000
    api_prefix: str = "/api"
    secret_key: str = "development-only-change-me"
    session_ttl_hours: int = 168
    cookie_secure: bool = False
    frontend_dist: Path = PROJECT_ROOT / "frontend" / "dist"

    data_dir: Path = PROJECT_ROOT / "data"
    database_path: Path = PROJECT_ROOT / "data" / "db" / "app.db"
    chroma_path: Path = PROJECT_ROOT / "data" / "chroma"
    uploads_path: Path = PROJECT_ROOT / "data" / "uploads"
    temp_path: Path = PROJECT_ROOT / "data" / "tmp"

    ai_mode: Literal["mock", "bailian"] = "bailian"
    bailian_api_key: str = ""
    bailian_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    bailian_native_base_url: str = "https://dashscope.aliyuncs.com/api/v1"
    bailian_chat_model: str = "deepseek-v4.1-flash"
    bailian_embedding_model: str = "text-embedding-v4"
    bailian_rerank_model: str = "gte-rerank-v2"
    ai_timeout_seconds: float = 60.0

    max_concurrent_chat: int = Field(default=8, ge=1, le=32)
    daily_chat_requests: int = Field(default=200, ge=1)
    user_requests_per_minute: int = Field(default=12, ge=1)
    max_upload_mb: int = Field(default=25, ge=1, le=200)
    retrieval_top_k: int = Field(default=20, ge=1, le=100)
    rerank_top_n: int = Field(default=5, ge=1, le=20)
    rerank_score_threshold: float = Field(default=0.15, ge=0.0, le=1.0)
    default_daily_token_budget: int = Field(default=100_000, ge=1_000)

    @property
    def database_url(self) -> str:
        return f"sqlite:///{self.database_path.as_posix()}"

    def ensure_directories(self) -> None:
        for path in (
            self.data_dir,
            self.database_path.parent,
            self.chroma_path,
            self.uploads_path,
            self.temp_path,
        ):
            path.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_directories()
    return settings
