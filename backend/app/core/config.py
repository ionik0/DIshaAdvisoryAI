"""Application settings, read from environment variables and an optional backend/.env file.

Secure by default: with no settings at all the app runs as production (API docs off, JSON logs,
no cross-origin access, HSTS on). Local development sets APP_ENV=development.
"""

from __future__ import annotations

import re
from decimal import Decimal
from functools import lru_cache
from typing import Literal

from fastapi import Request
from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All tunable values. Each field maps to an UPPER_CASE env var (APP_ENV, LOG_LEVEL, ...)."""

    # hide_input_in_errors: a bad setting must not print the other settings (passwords, keys)
    # into the startup error.
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", hide_input_in_errors=True
    )

    app_name: str = "Disha Advisory API"
    app_env: Literal["production", "development"] = "production"
    log_level: str = "INFO"
    # Websites allowed to call the API from a browser, as a JSON list, for example
    # CORS_ORIGINS=["https://disha-advisory-vert.vercel.app"]. Empty means none.
    cors_origins: list[str] = []
    # Largest request body accepted, in bytes. JSON requests are small; uploads get their own limit.
    max_body_bytes: int = Field(default=64 * 1024, gt=0)

    # Databases, by logical name only (CLAUDE.md rule 12). Each name has a DSN, a user and a
    # password, for example DB_ALPHA_DSN=dbhost:1521/FREEPDB1. A database whose DSN is empty is
    # not set up on this machine. Only app/core/db.py reads these.
    db_alpha_dsn: str = ""
    db_alpha_user: str = ""
    db_alpha_password: SecretStr = SecretStr("")
    db_sessions_dsn: str = ""
    db_sessions_user: str = ""
    db_sessions_password: SecretStr = SecretStr("")
    db_maint_dsn: str = ""
    db_maint_user: str = ""
    db_maint_password: SecretStr = SecretStr("")
    # Connections per database. Small, because Oracle Database Free has 2 GB of RAM (rule 16).
    db_pool_max: int = Field(default=4, ge=1, le=5)
    # Every database call has a time limit (rule 37).
    db_timeout_s: float = Field(default=5.0, gt=0, le=60)  # to connect, or to get a free connection
    db_call_timeout_s: float = Field(default=10.0, gt=0, le=120)  # for one query

    # Sign-in (Clerk). Tokens are checked with Clerk's public key, with no call to Clerk.
    # CLERK_JWT_KEY: the PEM public key from the Clerk dashboard (API keys, "Show JWT public key").
    # CLERK_ISSUER: the Clerk Frontend API URL, which tokens carry in "iss".
    # CLERK_AUTHORIZED_PARTIES: our frontend origins, as a JSON list; tokens carry one in "azp".
    clerk_jwt_key: SecretStr = SecretStr("")
    clerk_issuer: str = ""
    clerk_authorized_parties: list[str] = []
    # Clerk Backend API, used only by the DPDP deletion job to delete sign-in accounts (privacy
    # feature). Without CLERK_SECRET_KEY, account deletions wait; business deletions still run.
    clerk_secret_key: SecretStr = SecretStr("")
    clerk_api_url: str = "https://api.clerk.com/v1"
    clerk_timeout_s: float = Field(default=10.0, gt=0, le=60)
    clerk_max_retries: int = Field(default=2, ge=0, le=5)
    # Local testing only: with APP_ENV=development, the bearer token "dev" signs in as a fixed
    # test founder (user_dev), so Swagger works without Clerk. Production refuses to start with it.
    dev_sign_in: bool = False

    # Redis (Valkey) for short-lived counters such as fair-use limits, for example
    # REDIS_URL=redis://localhost:6379/0. Required in production; in development an empty value
    # keeps the counts in memory, in this process only.
    redis_url: SecretStr = SecretStr("")
    # Fair use per founder per day (pricing PDF v4, "Suggested"): stops scripts and resold accounts.
    fair_use_sessions_per_day: int = Field(default=10, ge=1, le=1000)

    # Groq (free tier) for the Free plan's models. GROQ_API_KEY is required in production; in
    # development without it, endpoints that need a model answer 503.
    groq_api_key: SecretStr = SecretStr("")
    groq_base_url: str = "https://api.groq.com/openai/v1"
    groq_timeout_s: float = Field(default=60.0, gt=0, le=300)  # one model call
    groq_max_retries: int = Field(default=2, ge=0, le=5)  # on 429 or 5xx

    # Amazon Bedrock for the paid plans' models. BEDROCK_API_KEY is a Bedrock API key, sent as a
    # bearer token. Empty: paid models are off (their boards answer 503 and production sells no
    # paid plan). Required in production when DAILY_SPEND_LIMIT_USD is above 0.
    bedrock_api_key: SecretStr = SecretStr("")
    # India only (user decision): Mumbai or Hyderabad, so client data stays in India (rule 10).
    bedrock_region: Literal["ap-south-1", "ap-south-2"] = "ap-south-1"
    bedrock_timeout_s: float = Field(default=90.0, gt=0, le=300)  # one model call
    bedrock_max_retries: int = Field(default=2, ge=0, le=5)  # on 429 or 5xx

    # Most money (US dollars, India-time day) that sessions on paid models may spend per day,
    # across all founders (usage feature). 0 keeps paid models switched off. Free models are
    # never limited by it.
    daily_spend_limit_usd: Decimal = Field(
        default=Decimal(0), ge=0, le=1000, max_digits=7, decimal_places=2
    )

    # Payments (Razorpay), billing feature. All empty: nothing can be bought (503). Development
    # accepts only test keys (rzp_test_...) and production only live ones (rzp_live_...), so real
    # money never moves on a developer's PC and a test payment never starts a real plan.
    razorpay_key_id: str = ""
    razorpay_key_secret: SecretStr = SecretStr("")
    razorpay_webhook_secret: SecretStr = SecretStr("")
    razorpay_api_url: str = "https://api.razorpay.com/v1"
    razorpay_timeout_s: float = Field(default=10.0, gt=0, le=60)
    # The founders' website. Razorpay sends them back to a page here after paying.
    app_url: str = "http://localhost:3000"

    # Disha's knowledge base (the kb/ service), knowledge feature. Both empty: the board answers
    # without it. KB_API_KEY is the same shared key the KB has; it signs every request (HMAC) and
    # never travels. KB_URL must be https://, except http://localhost in development.
    kb_url: str = ""
    kb_api_key: SecretStr = SecretStr("")
    kb_timeout_s: float = Field(default=8.0, gt=0, le=60)  # one /retrieve call

    # Disha's consultant contact, shown on the Personalised Call page (consultant feature). All
    # empty until Disha gives them (docs/QUESTIONS_FOR_LATER.md row 14); the page then says that
    # calling turns on later. They become links in the browser, so each has a strict shape: an
    # Indian mobile number (+91 and 10 digits), a plain email address, and a topmate.io page.
    consultant_phone: str = Field(default="", pattern=r"^(\+91[6-9][0-9]{9})?$")
    consultant_email: str = Field(
        default="",
        max_length=254,
        pattern=r"^([A-Za-z0-9._%+-]{1,64}@([A-Za-z0-9-]{1,63}\.)+[A-Za-z]{2,24})?$",
    )
    consultant_topmate_url: str = Field(
        default="", pattern=r"^(https://topmate\.io/[A-Za-z0-9_-]{1,100}(/[A-Za-z0-9_-]{1,100})?)?$"
    )

    # The Disha team members who may use the admin API (app/admin_main.py), as a JSON list of
    # Clerk user IDs (ANSWERS 120). Empty: nobody is an admin (fail closed). The admin API
    # checks it on every request; the founders' API never reads it.
    admin_user_ids: list[str] = Field(default=[], max_length=20)
    evaluation_snapshot: str = ""  # optional local JSON summary on the admin host
    evaluation_database: str = ""  # persistent SQLite file on the admin host
    evaluation_free_groq_key: SecretStr = SecretStr("")  # dedicated key from a free-only account

    # Most businesses one founder may have, so one account can't fill the Alpha DB (API4).
    max_businesses_per_user: int = Field(default=20, ge=1, le=1000)
    # Most sessions one business may have, so empty sessions can't pile up without end (API4).
    max_sessions_per_business: int = Field(default=1000, ge=1, le=100_000)

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @model_validator(mode="after")
    def _refuse_unsafe_production(self) -> Settings:
        """Stop the app at startup if production settings are unsafe (fail closed)."""
        # Model calls go out over HTTPS only (rule 29), in every environment.
        if not self.groq_base_url.startswith("https://"):
            raise ValueError("GROQ_BASE_URL must start with https://.")
        if not self.clerk_api_url.startswith("https://"):
            raise ValueError("CLERK_API_URL must start with https://.")
        self._check_payments()
        self._check_knowledge_base()
        for admin_id in self.admin_user_ids:
            if not re.fullmatch(r"user_[A-Za-z0-9]{1,59}", admin_id):
                raise ValueError("ADMIN_USER_IDS must list Clerk user IDs (user_...).")
        if not self.is_production:
            return self
        if self.dev_sign_in:
            raise ValueError("DEV_SIGN_IN is for local development only; turn it off.")
        for origin in self.cors_origins:
            if not origin.startswith("https://"):
                raise ValueError(
                    f"CORS origin {origin!r} is not allowed in production. "
                    "Use exact https:// origins only."
                )
        # Without these, nobody could sign in; refuse to start rather than run half set up.
        if not self.clerk_jwt_key.get_secret_value():
            raise ValueError("CLERK_JWT_KEY is required in production.")
        if not self.clerk_issuer.startswith("https://"):
            raise ValueError("CLERK_ISSUER must be the https:// Clerk Frontend API URL.")
        parties = self.clerk_authorized_parties
        if not parties or not all(party.startswith("https://") for party in parties):
            raise ValueError("CLERK_AUTHORIZED_PARTIES must list https:// frontend origins.")
        # In-memory counts would reset on restart and differ per process: refuse.
        if not self.redis_url.get_secret_value():
            raise ValueError("REDIS_URL is required in production.")
        if not self.groq_api_key.get_secret_value():
            raise ValueError("GROQ_API_KEY is required in production.")
        # Paid models switched on (a spend limit above 0) but no way to reach them: refuse.
        if self.daily_spend_limit_usd > 0 and not self.bedrock_api_key.get_secret_value():
            raise ValueError("BEDROCK_API_KEY is required when DAILY_SPEND_LIMIT_USD is above 0.")
        return self

    def _check_knowledge_base(self) -> None:
        """Refuse a half-set KB connection, or one without HTTPS (rule 29). Plain http is
        allowed only to this machine, in development, for running the KB locally."""
        key = self.kb_api_key.get_secret_value()
        if not self.kb_url and not key:
            return  # the KB is off
        if not self.kb_url or not key:
            raise ValueError("Set both KB_URL and KB_API_KEY, or neither.")
        if self.kb_url.startswith("https://"):
            return
        local = self.kb_url.startswith(("http://localhost:", "http://127.0.0.1:"))
        if self.is_production or not local:
            raise ValueError(
                "KB_URL must start with https:// (http://localhost only in development)."
            )

    def _check_payments(self) -> None:
        """Refuse half-set or wrong-mode Razorpay settings at startup (fail closed)."""
        if not self.razorpay_api_url.startswith("https://"):
            raise ValueError("RAZORPAY_API_URL must start with https://.")
        secret = self.razorpay_key_secret.get_secret_value()
        if not self.razorpay_key_id and not secret:
            return  # payments are off
        if not self.razorpay_key_id or not secret:
            raise ValueError("Set both RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET, or neither.")
        if not self.is_production:
            if not self.razorpay_key_id.startswith("rzp_test_"):
                raise ValueError("Development needs a Razorpay test key (rzp_test_...).")
            return
        if not self.razorpay_key_id.startswith("rzp_live_"):
            raise ValueError("Production needs a live Razorpay key (rzp_live_...).")
        if not self.razorpay_webhook_secret.get_secret_value():
            raise ValueError("RAZORPAY_WEBHOOK_SECRET is required with live payments.")
        if not self.app_url.startswith("https://"):
            raise ValueError("APP_URL must be the https:// address of the website.")


@lru_cache
def get_settings() -> Settings:
    """Settings are read once per process."""
    return Settings()


def app_settings(request: Request) -> Settings:
    """FastAPI dependency: the settings this app was built with (tests build apps with their
    own settings, so routes read them from the app, not from get_settings())."""
    return request.app.state.settings
