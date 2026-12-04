"""Application settings loaded from environment variables."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuration settings for CodeReviewer AI."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = Field(default="CodeReviewer AI")
    app_env: str = Field(default="development")
    log_level: str = Field(default="INFO")

    openai_api_key: str | None = Field(default=None)
    openai_model: str = Field(default="gpt-4o-mini")
    openai_timeout_seconds: float = Field(default=30.0, gt=0)
    openai_max_retries: int = Field(default=2, ge=0, le=5)

    max_code_length: int = Field(default=50000, ge=100, le=200000)

    github_api_base_url: str = Field(default="https://api.github.com")
    github_token: str | None = Field(default=None)
    github_timeout_seconds: float = Field(default=15.0, gt=0)
    github_max_files: int = Field(default=25, ge=1, le=50)
    github_max_file_size_bytes: int = Field(default=100_000, ge=1024, le=1_000_000)

    history_file_path: str = Field(default="data/review_history.json")

    auth_secret_key: str = Field(default="dev-change-me-in-production-codereviewer")
    auth_users_file_path: str = Field(default="data/users.json")
    auth_token_expire_hours: int = Field(default=24, ge=1, le=720)
    auth_required: bool = Field(default=False)
    demo_login_enabled: bool = Field(default=False)


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
