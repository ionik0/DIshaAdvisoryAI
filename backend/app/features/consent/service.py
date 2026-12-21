"""The consent feature's public entry point (other features call only this file).

``require_consent`` is the dependency later features (businesses, sessions, ...) put on their
endpoints: a signed-in founder who hasn't accepted the current consent text gets 403 with
code "consent_required", and the frontend shows the consent screen.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends

from app.core.db import Databases, get_databases
from app.core.security import ApiError
from app.features.consent import repository
from app.features.consent.config import CONSENT_VERSION, NOTICE
from app.features.consent.models import ConsentInput, ConsentStatus
from app.features.users import service as users
from app.features.users.service import CurrentUser, current_user

__all__ = ["ConsentInput", "ConsentStatus", "get_status", "record", "require_consent"]

log = logging.getLogger(__name__)


async def get_status(databases: Databases, user: CurrentUser) -> ConsentStatus:
    """The consent text and what this founder has agreed to."""
    row = await repository.latest(databases.get("alpha"), user.user_id)
    if row is None:
        return ConsentStatus(notice=NOTICE, accepted=False, anonymised_use=False, accepted_at=None)
    return ConsentStatus(
        notice=NOTICE,
        accepted=row["version"] == CONSENT_VERSION,
        anonymised_use=bool(row["anonymised_use"]),
        accepted_at=row["created_at"],
    )


async def record(databases: Databases, user: CurrentUser, choice: ConsentInput) -> ConsentStatus:
    """Record the founder's choices. Refuses (409) if they agreed to an older text."""
    if choice.version != CONSENT_VERSION:
        raise ApiError(409, "consent_outdated", "The consent text has changed. Please read it.")
    await users.get_me(databases, user)  # the users row must exist first (foreign key)
    await repository.add(
        databases.get("alpha"),
        record_id=uuid.uuid4().hex,
        user_id=user.user_id,
        version=CONSENT_VERSION,
        anonymised_use=choice.anonymised_use,
    )
    log.info("consent recorded", extra={"version": CONSENT_VERSION})
    return ConsentStatus(
        notice=NOTICE,
        accepted=True,
        anonymised_use=choice.anonymised_use,
        accepted_at=datetime.now(UTC),
    )


async def require_consent(
    user: Annotated[CurrentUser, Depends(current_user)],
    databases: Annotated[Databases, Depends(get_databases)],
) -> CurrentUser:
    """FastAPI dependency: the signed-in founder, only if they accepted the current text and
    their account is not deleted (privacy: hidden during the 30 days before removal)."""
    row = await repository.latest(databases.get("alpha"), user.user_id)
    if row is not None and row.get("account_deleted_at") is not None:
        raise ApiError(
            403,
            "account_deleted",
            "This account is deleted. Contact Disha within 30 days if it was a mistake.",
        )
    if row is None or row["version"] != CONSENT_VERSION:
        raise ApiError(403, "consent_required", "Please accept the consent terms first.")
    return user
