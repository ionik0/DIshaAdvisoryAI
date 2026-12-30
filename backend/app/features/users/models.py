"""Models for the users feature."""

from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict


class CurrentUser(BaseModel):
    """The signed-in founder. ``user_id`` is the Clerk user ID, taken only from a verified
    token, never from anything else the browser sends (CLAUDE.md rule 23)."""

    model_config = ConfigDict(frozen=True)

    user_id: str


class FounderRecord(BaseModel):
    """What we keep about one founder, for the admin dashboard. No name or email (Clerk)."""

    user_id: str
    joined_at: datetime
    last_seen_on: date | None
    deleted_at: datetime | None  # set while the account waits out its 30 days


class FounderCounts(BaseModel):
    founders: int  # accounts not deleted
    new_this_week: int
    active_today: int  # opened the app today, India time


class UserOut(BaseModel):
    """What GET /api/users/me returns. We keep no name, email or phone: Clerk holds those
    (DPDP data minimisation)."""

    user_id: str
    created_at: datetime
