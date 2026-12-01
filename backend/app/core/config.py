"""Application settings, read from environment variables and an optional .env file."""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All tunable values live here. Each field maps to an UPPER_CASE env var."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Disha Advisory API"
    log_level: str = "INFO"
    log_json: bool = False
    # JSON list in the env var, e.g. CORS_ORIGINS=["https://example.vercel.app"]
    cors_origins: list[str] = ["http://localhost:3000"]

    # Databases: one URL per logical name (CLAUDE.md rule 12). Empty means "not configured".
    # Format: oracle+oracledb://USER:PASSWORD@HOST:1521/?service_name=SERVICE
    # Secret because the URL holds the password; never printed or logged.
    db_alpha_dsn: SecretStr | None = None
    db_stage1_dsn: SecretStr | None = None
    db_stage2_dsn: SecretStr | None = None
    db_stage3_dsn: SecretStr | None = None
    db_stage4_dsn: SecretStr | None = None
    db_maint_dsn: SecretStr | None = None

    # Which database adapter builds the pools: oracle (real) | fake (tests).
    db_adapter: str = "oracle"
    # Small pools (rule 16): Oracle Database Free has 2 GB RAM.
    db_pool_min: int = Field(default=3, ge=1)  # connections kept open per database
    db_pool_max: int = Field(default=5, ge=1)  # hard limit per database when busy
    db_pool_timeout_s: float = Field(default=10.0, gt=0)  # wait for a free connection
    db_pool_recycle_s: int = Field(default=1800, gt=0)  # replace connections older than this
    db_health_timeout_s: float = Field(default=5.0, gt=0)  # per database, for /api/health/db

    @model_validator(mode="after")
    def _pool_min_not_above_max(self) -> Settings:
        if self.db_pool_min > self.db_pool_max:
            raise ValueError("DB_POOL_MIN must not be larger than DB_POOL_MAX")
        return self


@lru_cache
def get_settings() -> Settings:
    """Settings are read once per process."""
    return Settings()
