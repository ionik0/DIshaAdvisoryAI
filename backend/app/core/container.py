"""Wiring: builds the real adapters from settings. The only place that chooses an adapter.

Tests don't use this file; they hand the app fakes instead.
"""

from __future__ import annotations

import asyncio
import logging

from app.adapters.bedrock.llm import BedrockLLM
from app.adapters.clerk.accounts import ClerkAccountDirectory
from app.adapters.clerk.verifier import ClerkTokenVerifier
from app.adapters.fake.counters import FakeCounters
from app.adapters.fake.token_verifier import FakeTokenVerifier
from app.adapters.groq.llm import GroqLLM
from app.adapters.kb_client.client import KbClient
from app.adapters.oracle.database import OracleDatabase
from app.adapters.presidio.redactor import PresidioRedactor
from app.adapters.razorpay.payments import RazorpayGateway
from app.adapters.redis.counters import RedisCounters
from app.adapters.router.llm import ModelRouter
from app.core.config import Settings
from app.core.db import DB_NAMES, Databases, DatabaseUnavailableError, DbName, configured_targets
from app.core.ports import (
    LLM,
    AccountDirectory,
    Counters,
    CountersUnavailableError,
    Database,
    KnowledgeBase,
    PaymentGateway,
    Redactor,
    TokenVerifier,
)

log = logging.getLogger(__name__)


def build_llm(settings: Settings) -> LLM | None:
    """The model router over Groq (Free plan) and Amazon Bedrock (paid plans), or None when
    neither key is set. Each provider is built only when its key is set; the router answers 503
    for a model whose provider is missing. Production refuses to start without GROQ_API_KEY, and
    without BEDROCK_API_KEY when paid models are switched on. Called at startup; closed at
    shutdown."""
    groq: LLM | None = None
    groq_key = settings.groq_api_key.get_secret_value()
    if groq_key:
        groq = GroqLLM(
            groq_key, settings.groq_base_url, settings.groq_timeout_s, settings.groq_max_retries
        )
    else:
        log.warning("GROQ_API_KEY is empty: endpoints that need a model answer 503")

    bedrock: LLM | None = None
    bedrock_key = settings.bedrock_api_key.get_secret_value()
    if bedrock_key:
        bedrock = BedrockLLM(
            bedrock_key,
            settings.bedrock_region,
            settings.bedrock_timeout_s,
            settings.bedrock_max_retries,
        )
    else:
        log.warning("BEDROCK_API_KEY is empty: paid plans' boards answer 503")

    if groq is None and bedrock is None:
        return None
    return ModelRouter(groq, bedrock)


def build_account_directory(settings: Settings) -> AccountDirectory | None:
    """Clerk's Backend API for deleting sign-in accounts (the DPDP deletion job only), or None
    without CLERK_SECRET_KEY: account deletions then wait until it is set."""
    key = settings.clerk_secret_key.get_secret_value()
    if not key:
        log.warning("CLERK_SECRET_KEY is empty: account deletions wait until it is set")
        return None
    return ClerkAccountDirectory(
        key, settings.clerk_api_url, settings.clerk_timeout_s, settings.clerk_max_retries
    )


def build_payment_gateway(settings: Settings) -> PaymentGateway | None:
    """Razorpay, or None without its keys: buying a plan then answers 503."""
    if not settings.razorpay_key_id:
        log.warning("RAZORPAY_KEY_ID is empty: plans can't be bought here")
        return None
    return RazorpayGateway(
        settings.razorpay_key_id,
        settings.razorpay_key_secret.get_secret_value(),
        settings.razorpay_webhook_secret.get_secret_value(),
        settings.razorpay_api_url,
        settings.razorpay_timeout_s,
    )


def build_knowledge_base(settings: Settings) -> KnowledgeBase | None:
    """The KB client, or None without KB_URL: the board then answers without the KB."""
    if not settings.kb_url:
        log.warning("KB_URL is empty: the board answers without the knowledge base")
        return None
    return KbClient(settings.kb_url, settings.kb_api_key.get_secret_value(), settings.kb_timeout_s)


def build_redactor() -> Redactor:
    """Presidio. Its language model (about 1 GB of RAM) loads on first use, not here."""
    return PresidioRedactor()


DEV_TOKEN = "dev"  # noqa: S105 (a fixed local-testing token, refused outside development)
DEV_USER_ID = "user_dev"


def build_token_verifier(settings: Settings) -> TokenVerifier | None:
    """The sign-in checker, or None when Clerk is not set up (allowed only in development,
    where every protected endpoint then answers 401). A bad key stops the app at startup."""
    if settings.dev_sign_in and not settings.is_production:  # settings refuse it in production
        log.warning(
            "DEV SIGN-IN IS ON: the token 'dev' signs in as user_dev. Local testing only."
        )
        return FakeTokenVerifier({DEV_TOKEN: DEV_USER_ID})
    key = settings.clerk_jwt_key.get_secret_value()
    if not key:
        log.info("sign-in not set up here: protected endpoints answer 401")
        return None
    return ClerkTokenVerifier(key, settings.clerk_issuer, settings.clerk_authorized_parties)


def build_counters(settings: Settings) -> Counters:
    """Redis counters, or in-memory ones in development when REDIS_URL is empty (production
    refuses to start without it). Nothing connects until the first use."""
    url = settings.redis_url.get_secret_value()
    if url:
        return RedisCounters(url)
    log.warning("REDIS_URL is empty: fair-use counts are kept in this process only")
    return FakeCounters()


async def check_counters(counters: Counters) -> None:
    """Log whether Redis answers. The app starts either way; requests needing it get 503."""
    try:
        await counters.ping()
    except CountersUnavailableError:
        log.warning("redis not reachable")
    else:
        log.info("redis ready")


async def open_databases(settings: Settings) -> Databases:
    """Open a pool for each database set up on this machine, check that each one answers, and
    log the result. The app starts even if one is down: requests that need it get 503 until it
    is back."""
    by_name: dict[DbName, Database] = {
        name: OracleDatabase(name, target, settings)
        for name, target in configured_targets(settings).items()
    }
    # Check all of them at the same time, not one after another (rule 37).
    await asyncio.gather(*(_check(name, database) for name, database in by_name.items()))

    missing = sorted(DB_NAMES - set(by_name))
    if missing:
        log.info("databases not set up here", extra={"dbs": ",".join(missing)})
    return Databases(by_name)


async def _check(name: str, database: Database) -> None:
    """Log whether a database answers. Logs the name and an error code only, never the host."""
    try:
        await database.fetch_one("SELECT 1 AS ok FROM dual", {})
    except DatabaseUnavailableError as exc:
        log.warning("database not reachable", extra={"db": name, "reason": exc.reason})
    else:
        log.info("database ready", extra={"db": name})
