"""The users feature's public entry point (other features call only this file).

``current_user`` is the FastAPI dependency that makes an endpoint require sign-in, like
Spring Security's authenticated user. app/main.py puts it on every router except /api/health,
so endpoints are protected by default (CLAUDE.md rule 23).
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime, timedelta, timezone
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.db import Databases
from app.core.ports import Counters, CountersUnavailableError, InvalidTokenError, TokenVerifier
from app.core.security import NotSignedInError
from app.features.users import repository
from app.features.users.models import CurrentUser, FounderCounts, FounderRecord, UserOut

__all__ = [
    "MAX_IDS",
    "CurrentUser",
    "FounderCounts",
    "FounderRecord",
    "UserOut",
    "counts",
    "current_user",
    "founders_by_id",
    "get_me",
    "mark_seen",
]

log = logging.getLogger(__name__)

MAX_IDS = repository.MAX_IDS  # founders founders_by_id() takes at once
_IST = timezone(timedelta(hours=5, minutes=30))
_SEEN_KEEP_S = 2 * 24 * 3600  # the "already written today" marker is kept 2 days

# Reads "Authorization: Bearer <token>". It also adds the Authorize button to the /docs page.
_bearer = HTTPBearer(auto_error=False, description="Clerk session token")


async def current_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> CurrentUser:
    """The signed-in founder. Raises NotSignedInError (401) without a valid token."""
    verifier: TokenVerifier | None = request.app.state.token_verifier
    if verifier is None:
        raise NotSignedInError("sign_in_not_set_up")
    if credentials is None:
        raise NotSignedInError("no_token")
    try:
        verified = verifier.verify(credentials.credentials)
    except InvalidTokenError as exc:
        raise NotSignedInError(exc.reason) from exc
    return CurrentUser(user_id=verified.user_id)


def _today_ist(now: datetime) -> date:
    return now.astimezone(_IST).date()


async def mark_seen(
    databases: Databases, counters: Counters, user: CurrentUser, now: datetime | None = None
) -> None:
    """Record that the founder opened the app today (ANSWERS 123), at most one database write
    per founder per day: Redis remembers that today's write was done. Call it only for a founder
    who gave consent, so their row exists. Never fails the request: if Redis is down, the day is
    simply not recorded."""
    now = now or datetime.now(UTC)
    today = _today_ist(now)
    key = f"seen:{user.user_id}:{today.isoformat()}"
    try:
        first_today = await counters.add_one(key, _SEEN_KEEP_S) == 1
    except CountersUnavailableError:
        log.warning("last seen not recorded: counters unavailable")
        return
    if first_today:
        await repository.mark_seen(databases.get("alpha"), user.user_id, today)


async def counts(databases: Databases, now: datetime | None = None) -> FounderCounts:
    """Founders in total, new in the last 7 days, and active today (admin overview)."""
    now = now or datetime.now(UTC)
    row = await repository.counts(databases.get("alpha"), _today_ist(now), now - timedelta(days=7))
    return FounderCounts(
        founders=int(row["founders"] or 0),
        new_this_week=int(row["new_this_week"] or 0),
        active_today=int(row["active_today"] or 0),
    )


async def founders_by_id(databases: Databases, user_ids: list[str]) -> dict[str, FounderRecord]:
    """Our records for up to 20 founders, in one query (admin founders list)."""
    rows = await repository.by_ids(databases.get("alpha"), user_ids)
    return {
        row["user_id"]: FounderRecord(
            user_id=row["user_id"],
            joined_at=row["created_at"],
            last_seen_on=_as_date(row["last_seen_on"]),
            deleted_at=row["deleted_at"],
        )
        for row in rows
    }


def _as_date(value: date | datetime | None) -> date | None:
    """Oracle DATE comes back as a datetime; the day is what counts."""
    if isinstance(value, datetime):
        return value.date()
    return value


async def get_me(databases: Databases, user: CurrentUser) -> UserOut:
    """The founder's own record, created on first sign-in."""
    row = await repository.get_or_create(databases.get("alpha"), user.user_id)
    return UserOut(user_id=row["user_id"], created_at=row["created_at"])
