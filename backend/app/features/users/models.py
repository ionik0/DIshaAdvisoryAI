"""Models for the users feature."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class CurrentUser(BaseModel):
    """The signed-in founder. ``user_id`` is the Clerk user ID, taken only from a verified
    token, never from anything else the browser sends (CLAUDE.md rule 23)."""

    model_config = ConfigDict(frozen=True)

    user_id: str


class UserOut(BaseModel):
    """What GET /api/users/me returns. We keep no name, email or phone: Clerk holds those
    (DPDP data minimisation)."""

    user_id: str
    created_at: datetime
