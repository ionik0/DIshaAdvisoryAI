"""KB settings, read from environment variables and an optional kb/.env file.

Secure by default: with no settings the service runs as production (docs off, JSON logs, HSTS
on) and refuses to start until the production settings are safe (fail closed).
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

MIN_KEY_LENGTH = 32
"""Shortest shared signing key accepted in production (secrets.token_urlsafe(32) gives 43)."""


class Settings(BaseSettings):
    """Every field maps to an UPPER_CASE env var (APP_ENV, KB_API_KEY, ...)."""

    # hide_input_in_errors: a bad setting must not print the other settings into the error.
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", hide_input_in_errors=True
    )

    app_name: str = "Disha KB"
    app_env: Literal["production", "development"] = "production"
    log_level: str = "INFO"
    # /embed takes up to 16 texts of 4,000 characters; Hindi text is 3 bytes a character.
    max_body_bytes: int = Field(default=256 * 1024, gt=0, le=1024 * 1024)

    # Request signing (HMAC-SHA256). The backend holds the same key; it never travels.
    kb_api_key: SecretStr = SecretStr("")
    signature_max_age_s: int = Field(default=60, ge=10, le=300)

    # The kb database (logical name "kb"). One DSN, one user per role (least privilege):
    # read for /retrieve and /ask, write for ingestion, uploads and privacy, owner for migrations.
    db_kb_dsn: str = ""
    db_kb_read_user: str = ""
    db_kb_read_password: SecretStr = SecretStr("")
    db_kb_write_user: str = ""
    db_kb_write_password: SecretStr = SecretStr("")
    db_kb_owner_user: str = ""
    db_kb_owner_password: SecretStr = SecretStr("")
    db_kb_schema: str = Field(default="KB_OWNER", pattern=r"^[A-Z][A-Z0-9_]{0,29}$")
    # KB_TEST: the only schema a restore may write to (Rule 0). Same database, own tables.
    db_kb_test_user: str = ""
    db_kb_test_password: SecretStr = SecretStr("")

    # Nightly backup (Slice 7b, ANSWERS 116). The key encrypts every backup file: keep a copy
    # outside the servers (a password manager); without it no backup can be read.
    kb_backup_key: SecretStr = SecretStr("")  # 32 random bytes, base64 (kb_backup.py new-key)
    kb_backup_dir: Path | None = None  # folder on the server's block volume
    # A write-only pre-authenticated request URL for the backup bucket (Oracle Object Storage,
    # India region). Write-only, so a stolen server can't read or change older backups.
    kb_backup_par_url: SecretStr = SecretStr("")
    # Second copy of the PUBLIC content only, on Cloudflare R2 (ANSWERS 127). All four or none.
    kb_r2_account_id: str = Field(default="", pattern=r"^(?:[0-9a-f]{32})?$")
    kb_r2_bucket: str = Field(default="", pattern=r"^(?:[a-z0-9][a-z0-9-]{1,61}[a-z0-9])?$")
    kb_r2_access_key_id: SecretStr = SecretStr("")
    kb_r2_secret_access_key: SecretStr = SecretStr("")
    db_pool_max: int = Field(default=4, ge=1, le=5)  # Always Free DB: keep pools small
    db_timeout_s: float = Field(default=5.0, gt=0, le=60)  # connect, or wait for a connection
    db_call_timeout_s: float = Field(default=10.0, gt=0, le=120)  # one query

    # Alert emails from the scheduled jobs (Brevo free plan, 300 a day; ANSWERS 124). All three or
    # none. The sender address must be confirmed in Brevo first.
    brevo_api_key: SecretStr = SecretStr("")
    alert_email_from: SecretStr = SecretStr("")
    alert_email_to: SecretStr = SecretStr("")

    # Local models (int8 ONNX, CPU). Files come from scripts/download_models.py.
    models_dir: Path = Path(__file__).resolve().parents[2] / "models"
    model_threads: int = Field(default=2, ge=1, le=8)  # CPU threads per model call
    rerank_candidates: int = Field(default=20, ge=5, le=50)  # 10 halves reranking time

    # Web fallback (Tavily free tier: 1,000 searches a month). No key = no web search.
    tavily_api_key: SecretStr = SecretStr("")
    web_search_daily_cap: int = Field(default=33, ge=0, le=10_000)  # all founders together
    web_timeout_s: float = Field(default=10.0, gt=0, le=30)

    # /ask answers (Groq free tier: 200,000 tokens a day per model, shared with the board's Free
    # sessions on the same model). No key = /ask answers 503. The plan quota per founder is the
    # backend's (quick tasks); this cap only protects the shared free limit (ANSWERS row 104).
    groq_api_key: SecretStr = SecretStr("")
    ask_daily_cap: int = Field(default=20, ge=0, le=1000)  # all founders together, India days
    groq_timeout_s: float = Field(default=20.0, gt=0, le=60)

    # Official statistics APIs used by the dataset loaders (World Bank, data.gov.in).
    data_gov_in_api_key: SecretStr = SecretStr("")  # no key = data.gov.in figures can't load
    # SEC asks every request to name the requester and a contact email; kept secret, sent to
    # sec.gov only. Empty = SEC Form D figures can't load.
    sec_contact_email: SecretStr = SecretStr("")
    dataset_timeout_s: float = Field(default=20.0, gt=0, le=60)

    @field_validator("kb_backup_dir", mode="before")
    @classmethod
    def _backup_dir(cls, value: object) -> object:
        """Empty means not set (not the current folder); a set folder must be absolute, so a
        backup never lands wherever the job happened to start."""
        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        if not Path(str(value)).is_absolute():
            raise ValueError("KB_BACKUP_DIR must be an absolute folder path.")
        return value

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @model_validator(mode="after")
    def _refuse_unsafe_production(self) -> Settings:
        if not self.is_production:
            return self
        if len(self.kb_api_key.get_secret_value()) < MIN_KEY_LENGTH:
            raise ValueError(f"KB_API_KEY must be at least {MIN_KEY_LENGTH} characters.")
        if not (self.db_kb_dsn and self.db_kb_read_user and self.db_kb_write_user):
            raise ValueError("DB_KB_DSN, DB_KB_READ_USER and DB_KB_WRITE_USER are required.")
        return self


@lru_cache
def get_settings() -> Settings:
    """Read once per process."""
    return Settings()
