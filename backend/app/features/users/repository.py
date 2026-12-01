"""Alpha DB access for the users feature. Every query is keyed by the user's own ID."""

from __future__ import annotations

from typing import LiteralString

from app.core.ports import Database, Row

_SELECT: LiteralString = "SELECT user_id, created_at FROM users WHERE user_id = :user_id"

# MERGE adds the row only if it isn't there, so two first requests at the same moment
# can't create it twice or fail.
_INSERT_IF_MISSING: LiteralString = (
    "MERGE INTO users u USING dual ON (u.user_id = :user_id) "
    "WHEN NOT MATCHED THEN INSERT (user_id) VALUES (:user_id)"
)


async def get_or_create(alpha: Database, user_id: str) -> Row:
    """The user's row, created on first sign-in. One round trip once the row exists."""
    row = await alpha.fetch_one(_SELECT, {"user_id": user_id})
    if row is None:
        await alpha.execute(_INSERT_IF_MISSING, {"user_id": user_id})
        row = await alpha.fetch_one(_SELECT, {"user_id": user_id})
    if row is None:
        raise RuntimeError("The user row is missing right after it was added.")
    return row
