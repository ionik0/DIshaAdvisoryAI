"""Alpha DB access for uploaded files. Every query is keyed by business_id (rule 9).

The one DELETE removes a single file's row, after the founder asked for it and after the KB
deleted its passages (CLAUDE.md Rule 0: a founder removing one of their own files; both
developers review this before merge to main)."""

from __future__ import annotations

from datetime import datetime
from typing import LiteralString

from app.core.ports import Database, Row

_LIST: LiteralString = (
    "SELECT document_id, file_name, kind, size_bytes, status, passages, flagged_json, message, "
    "created_at "
    "FROM documents WHERE business_id = :business_id "
    "ORDER BY created_at DESC FETCH FIRST :limit ROWS ONLY"
)

_GET: LiteralString = (
    "SELECT document_id, file_name, kind, size_bytes, status, passages, flagged_json, message, "
    "created_at "
    "FROM documents WHERE document_id = :document_id AND business_id = :business_id"
)

_COUNT_ACTIVE: LiteralString = (
    "SELECT COUNT(*) AS files FROM documents "
    "WHERE business_id = :business_id AND status IN ('reading', 'loaded')"
)

_INSERT: LiteralString = (
    "INSERT INTO documents (document_id, business_id, file_name, kind, size_bytes, status, "
    "passages, flagged_json, created_at, finished_at) VALUES (:document_id, :business_id, "
    ":file_name, :kind, :size_bytes, 'reading', NULL, NULL, :created_at, NULL)"
)

_FINISH: LiteralString = (
    "UPDATE documents SET status = :status, passages = :passages, flagged_json = :flagged_json, "
    "message = :message, finished_at = :now "
    "WHERE document_id = :document_id AND business_id = :business_id AND status = 'reading'"
)

_MARK_STUCK: LiteralString = (
    "UPDATE documents SET status = 'failed', finished_at = :now "
    "WHERE business_id = :business_id AND status = 'reading' AND created_at < :cutoff"
)

_DELETE_ONE: LiteralString = (
    "DELETE FROM documents WHERE document_id = :document_id AND business_id = :business_id"
)


async def list_for_business(alpha: Database, business_id: str, limit: int) -> list[Row]:
    """The business's files, newest first."""
    return await alpha.fetch_all(_LIST, {"business_id": business_id}, limit=limit)


async def get(alpha: Database, business_id: str, document_id: str) -> Row | None:
    return await alpha.fetch_one(_GET, {"document_id": document_id, "business_id": business_id})


async def count_active(alpha: Database, business_id: str) -> int:
    """Files being read or stored for this business."""
    row = await alpha.fetch_one(_COUNT_ACTIVE, {"business_id": business_id})
    return int(row["files"]) if row is not None else 0


async def add(alpha: Database, row: dict[str, object]) -> None:
    await alpha.execute(_INSERT, row)


async def finish(
    alpha: Database,
    business_id: str,
    document_id: str,
    status: str,
    passages: int | None,
    flagged_json: str | None,
    message: str | None,
    now: datetime,
) -> None:
    """Save how the reading ended. Only a row still "reading" changes."""
    params = {"document_id": document_id, "business_id": business_id, "status": status,
              "passages": passages, "flagged_json": flagged_json, "message": message, "now": now}
    await alpha.execute(_FINISH, params)


async def mark_stuck(alpha: Database, business_id: str, cutoff: datetime, now: datetime) -> None:
    """Files of this business still "reading" since before `cutoff` become "failed"."""
    params = {"business_id": business_id, "cutoff": cutoff, "now": now}
    await alpha.execute(_MARK_STUCK, params)


async def delete_one(alpha: Database, business_id: str, document_id: str) -> None:
    """Remove one file's row (the founder asked; the KB has deleted its passages)."""
    await alpha.execute(_DELETE_ONE, {"document_id": document_id, "business_id": business_id})
