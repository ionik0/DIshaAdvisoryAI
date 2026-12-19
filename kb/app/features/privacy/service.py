"""Hide, restore and permanently delete one business's KB data.

The backend's `privacy` feature is the single DPDP deletion job (docs/DATA_MODEL.md): it owns
the founder's keep-or-delete choice, the 1-year timer and the reminder email, and calls these
three functions through the routes. The KB keeps nothing per business in memory, so there is
no cache to clear. Each change and its kb_ingest_log row are saved in one transaction (K12);
the log names the actor "dpdp job" and the business ID only, never a person.
"""

from __future__ import annotations

import logging

from app.core.ports import WriteDatabase
from app.features.ingestion.service import log_step
from app.features.privacy import repository
from app.features.privacy.models import PrivacyResult

__all__ = ["delete", "hide", "restore"]

log = logging.getLogger(__name__)
ACTOR = "dpdp job"


async def hide(writer: WriteDatabase, business_id: str) -> PrivacyResult:
    """The founder deleted the business but kept its data: its passages stop being used.
    Calling it again changes nothing."""
    key = {"business_id": business_id}
    count = await writer.fetch_one(repository.COUNT_VISIBLE, key, business_id=business_id)
    passages = int(count["passages"]) if count else 0
    changed = await writer.execute_batch([
        (repository.HIDE, [key]),
        log_step(business_id, "hide", passages, ACTOR),
    ], business_id=business_id)
    log.info("business data hidden", extra={"passages": changed[0]})
    return PrivacyResult(business_id=business_id, action="hide", passages=changed[0])


async def restore(writer: WriteDatabase, business_id: str) -> PrivacyResult:
    """The founder brought the business back within the year: its passages are used again."""
    key = {"business_id": business_id}
    count = await writer.fetch_one(repository.COUNT_HIDDEN, key, business_id=business_id)
    passages = int(count["passages"]) if count else 0
    changed = await writer.execute_batch([
        (repository.RESTORE, [key]),
        log_step(business_id, "restore", passages, ACTOR),
    ], business_id=business_id)
    log.info("business data restored", extra={"passages": changed[0]})
    return PrivacyResult(business_id=business_id, action="restore", passages=changed[0])


async def delete(writer: WriteDatabase, business_id: str) -> PrivacyResult:
    """Permanently removes the business's passages and feedback (hidden or not): the founder
    chose to delete, the kept year ran out, or the whole account was deleted. Cannot be
    undone. Calling it again deletes nothing more."""
    key = {"business_id": business_id}
    count = await writer.fetch_one(repository.COUNT_ALL, key, business_id=business_id)
    passages = int(count["passages"]) if count else 0
    changed = await writer.execute_batch([
        (repository.DELETE_FEEDBACK, [key]),
        (repository.DELETE_PASSAGES, [key]),
        log_step(business_id, "delete", passages, ACTOR),
    ], business_id=business_id)
    log.info("business data deleted", extra={"passages": changed[1], "feedback": changed[0]})
    return PrivacyResult(business_id=business_id, action="delete", passages=changed[1],
                         feedback=changed[0])
