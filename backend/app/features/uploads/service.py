"""Uploads: the only entry point other features may call.

A founder on a paid plan can upload their own files (PDF, DOCX, TXT, CSV, JPG, PNG; at most
10 MB) for one business. The file is not kept here: the KB (kb/ service, POST /documents) reads
it, removes personal details and stores its passages, private to that business. The board and
quick questions then search them (`include_private`). Choices: docs/ANSWERS.md row 107.

Reading takes up to about 2 minutes, so it runs as a background task after the reply: the page
shows the status ("reading", then "loaded", "needs_changes" or "failed") and asks again.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from datetime import time as day_time
from uuid import uuid4

from app.core.db import Databases
from app.core.ports import (
    Counters,
    CountersUnavailableError,
    KnowledgeBase,
    KnowledgeBaseError,
    KnowledgeBaseUnreadableError,
    Row,
)
from app.core.security import ApiError
from app.features.billing.service import ActivePlan
from app.features.businesses import service as businesses
from app.features.quotas.service import IST
from app.features.uploads import repository
from app.features.uploads.config import (
    MAX_FILES_PER_BUSINESS,
    MAX_FLAGGED_JSON_CHARS,
    MAX_FLAGGED_LINE_CHARS,
    MAX_FLAGGED_LINES,
    MAX_LISTED,
    MAX_READING_AT_ONCE,
    MAX_UPLOADS_PER_DAY,
    STUCK_AFTER_S,
)
from app.features.uploads.models import (
    DocumentOut,
    DocumentsOut,
    DocumentStatus,
    UploadInput,
)
from app.features.users.service import CurrentUser

__all__ = ["ReadJob", "documents_of", "read_document", "remove", "upload"]

log = logging.getLogger(__name__)

_DAY_KEEP_S = 2 * 24 * 60 * 60  # the daily counter is kept 2 days, then Redis drops it
# Files read by the KB at the same time, across all founders (it runs on a small free server).
_reading_slots = asyncio.Semaphore(MAX_READING_AT_ONCE)


@dataclass(frozen=True)
class ReadJob:
    """Everything the background reading needs. The file content lives only in memory, for the
    time of the reading (ANSWERS 107: originals are not kept)."""

    business_id: str
    document_id: str
    file_name: str
    kind: str
    content_base64: str
    keep_names: tuple[str, ...]  # names the KB must not remove as personal details
    day_key: str  # the founder's daily upload counter, given back if the reading fails


def _unavailable() -> ApiError:
    return ApiError(503, "uploads_unavailable",
                    "File upload is not available right now. Please try again later.")


def _midnight_ist(now: datetime) -> datetime:
    return datetime.combine(now.astimezone(IST).date() + timedelta(days=1), day_time(0, 0),
                            tzinfo=IST)


def _flagged_lines(flagged_json: str | None) -> list[str]:
    if not flagged_json:
        return []
    lines = json.loads(flagged_json)
    return [str(line) for line in lines]


def _to_out(row: Row) -> DocumentOut:
    return DocumentOut(
        document_id=row["document_id"],
        file_name=row["file_name"],
        kind=row["kind"],
        size_bytes=int(row["size_bytes"]),
        status=row["status"],
        passages=None if row["passages"] is None else int(row["passages"]),
        flagged_lines=_flagged_lines(row["flagged_json"]),
        message=row["message"],
        created_at=row["created_at"],
    )


async def _mark_stuck(databases: Databases, business_id: str, now: datetime) -> None:
    """A file still "reading" long after it started was cut off (for example by a restart)."""
    cutoff = now - timedelta(seconds=STUCK_AFTER_S)
    await repository.mark_stuck(databases.get("alpha"), business_id, cutoff, now)


async def documents_of(
    databases: Databases, user: CurrentUser, active: ActivePlan, business_id: str,
    now: datetime | None = None,
) -> DocumentsOut:
    """The business's files, newest first. 404 if the business is not the founder's."""
    now = now or datetime.now(UTC)
    await businesses.get(databases, user, business_id)  # 404 if not theirs
    await _mark_stuck(databases, business_id, now)
    rows = await repository.list_for_business(databases.get("alpha"), business_id, MAX_LISTED)
    return DocumentsOut(
        can_upload=active.plan.document_upload,
        max_files=MAX_FILES_PER_BUSINESS,
        documents=[_to_out(row) for row in rows],
    )


async def upload(
    databases: Databases,
    counters: Counters,
    kb: KnowledgeBase | None,
    user: CurrentUser,
    active: ActivePlan,
    business_id: str,
    data: UploadInput,
    now: datetime | None = None,
) -> tuple[DocumentOut, ReadJob]:
    """Accept one file: check the plan and limits, save a "reading" row, and return the job the
    route runs in the background. Refuses with 403, 404, 409, 429 or 503."""
    now = now or datetime.now(UTC)
    if not active.plan.document_upload:
        raise ApiError(403, "not_in_plan", "Document upload is included in paid plans.")
    business = await businesses.get(databases, user, business_id)  # 404 if not theirs
    if kb is None:
        raise _unavailable()
    alpha = databases.get("alpha")
    await _mark_stuck(databases, business_id, now)
    if await repository.count_active(alpha, business_id) >= MAX_FILES_PER_BUSINESS:
        raise ApiError(409, "too_many_files",
                       f"This business already has {MAX_FILES_PER_BUSINESS} files. "
                       "Remove one to add another.")

    today = now.astimezone(IST).date().isoformat()
    day_key = f"uploads:{user.user_id}:{today}"
    if await counters.add_one(day_key, _DAY_KEEP_S) > MAX_UPLOADS_PER_DAY:
        await counters.take_one_back(day_key)
        seconds = max(1, int((_midnight_ist(now) - now).total_seconds()))
        raise ApiError(429, "uploads_today",
                       f"You can upload {MAX_UPLOADS_PER_DAY} files a day. Please try tomorrow.",
                       {"Retry-After": str(seconds)})

    document_id = str(uuid4())  # the KB needs a UUID4 with dashes
    size_bytes = data.size_bytes()
    row = {"document_id": document_id, "business_id": business.business_id,
           "file_name": data.file_name, "kind": data.kind.value, "size_bytes": size_bytes,
           "created_at": now}
    try:
        await repository.add(alpha, row)
    except BaseException:
        await counters.take_one_back(day_key)  # nothing may stay taken
        raise
    log.info("upload accepted", extra={"kind": data.kind.value, "bytes": size_bytes})
    out = DocumentOut(document_id=document_id, file_name=data.file_name, kind=data.kind,
                      size_bytes=size_bytes, status=DocumentStatus.READING, passages=None,
                      flagged_lines=[], message=None, created_at=now)
    job = ReadJob(business_id=business.business_id, document_id=document_id,
                  file_name=data.file_name, kind=data.kind.value, content_base64=data.content,
                  keep_names=(business.name,), day_key=day_key)
    return out, job


def _flagged_json(lines: tuple[str, ...]) -> str | None:
    """The flagged lines as ASCII-only JSON that fits the 4,000-byte column: at most 10 lines of
    300 characters, fewer if the JSON would still be too long."""
    kept = [line[:MAX_FLAGGED_LINE_CHARS] for line in lines[:MAX_FLAGGED_LINES]]
    while kept:
        text = json.dumps(kept, ensure_ascii=True)
        if len(text) <= MAX_FLAGGED_JSON_CHARS:
            return text
        kept.pop()
    return None


async def read_document(
    databases: Databases, counters: Counters, kb: KnowledgeBase, job: ReadJob
) -> None:
    """Background task: the KB reads the file, then the row records how it ended. Never raises
    (nobody is waiting for it); on any failure the row becomes "failed" and the day's upload is
    given back. When the KB says why it could not read the file, that sentence is saved for the
    founder."""
    started = time.perf_counter()
    status = DocumentStatus.FAILED
    passages: int | None = None
    flagged: str | None = None
    message: str | None = None
    try:
        async with _reading_slots:
            result = await kb.upload_document(
                job.business_id, job.document_id, job.file_name, job.kind,
                job.content_base64, job.keep_names,
            )
        if result.status == "loaded":
            status, passages = DocumentStatus.LOADED, result.passages
        elif result.status == "needs_changes":
            status, flagged = DocumentStatus.NEEDS_CHANGES, _flagged_json(result.flagged_lines)
    except KnowledgeBaseUnreadableError as exc:
        message = exc.message  # never logged: it is shown to the founder only
        log.info("upload reading failed: kb could not read the file")
    except KnowledgeBaseError:
        log.warning("upload reading failed: kb error")
    except Exception:
        log.exception("upload reading failed")
    if status == DocumentStatus.FAILED:
        try:
            await counters.take_one_back(job.day_key)
        except CountersUnavailableError:
            log.warning("upload counter not given back")
    try:
        await repository.finish(databases.get("alpha"), job.business_id, job.document_id,
                                status.value, passages, flagged, message, datetime.now(UTC))
    except Exception:
        # The row stays "reading" and is marked failed after STUCK_AFTER_S.
        log.exception("upload status not saved")
    # The kind, status and counts only: never the file name or content (rule 26).
    log.info("upload read", extra={
        "kind": job.kind,
        "status": status.value,
        "passages": passages,
        "ms": round((time.perf_counter() - started) * 1000),
    })


async def remove(
    databases: Databases,
    kb: KnowledgeBase | None,
    user: CurrentUser,
    business_id: str,
    document_id: str,
    now: datetime | None = None,
) -> None:
    """Delete one of the founder's files: its passages in the KB first, then its row. 404 if the
    business or file is not theirs, 409 while it is being read, 503 if the KB can't delete it
    (then nothing is removed, so the founder can try again)."""
    now = now or datetime.now(UTC)
    await businesses.get(databases, user, business_id)  # 404 if not theirs
    alpha = databases.get("alpha")
    await _mark_stuck(databases, business_id, now)
    row = await repository.get(alpha, business_id, document_id)
    if row is None:
        raise ApiError(404, "not_found", "File not found.")
    if row["status"] == DocumentStatus.READING:
        raise ApiError(409, "still_reading",
                       "This file is still being read. Please try again in a few minutes.")
    if kb is None:
        raise _unavailable()
    # Always asked, whatever the status: a "failed" file may still have passages in the KB.
    try:
        deleted = await kb.delete_document(business_id, document_id)
    except KnowledgeBaseError as exc:
        log.warning("upload removal failed: kb error")
        raise _unavailable() from exc
    await repository.delete_one(alpha, business_id, document_id)
    log.info("upload removed", extra={"kind": row["kind"], "passages": deleted})
