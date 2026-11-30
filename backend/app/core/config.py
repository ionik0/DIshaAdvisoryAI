"""Application settings, read from environment variables and an optional .env file."""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All tunable values live here. Each field maps to an UPPER_CASE env var."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Disha Advisory API"
    log_level: str = "INFO"
    log_json: bool = False
    # JSON list in the env var, e.g. CORS_ORIGINS=["https://example.vercel.app"]
    cors_origins: list[str] = ["http://localhost:3000"]


@lru_cache
def get_settings() -> Settings:
    """Settings are read once per process."""
    return Settings()
