"""Wiring: builds the real adapters from settings. The only place that chooses an adapter.

Tests don't use this file; they hand the app fakes instead.
"""

from __future__ import annotations

import asyncio
import logging

from app.adapters.clerk.verifier import ClerkTokenVerifier
from app.adapters.fake.counters import FakeCounters
from app.adapters.fake.token_verifier import FakeTokenVerifier
from app.adapters.oracle.database import OracleDatabase
from app.adapters.redis.counters import RedisCounters
from app.core.config import Settings
from app.core.db import DB_NAMES, Databases, DatabaseUnavailableError, DbName, configured_targets
from app.core.ports import Counters, CountersUnavailableError, Database, TokenVerifier

log = logging.getLogger(__name__)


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
