"""Founder feedback on KB passages, and the totals for Disha's maintenance pages.

The founder presses Helpful or Wrong under a boardroom answer; the backend sends the KB
passages that answer cited (feedback on the whole answer is the backend's own, in its maint
database). Each business has one answer per passage: a new click replaces the old one. The
note has personal details removed before it is stored, and is never shown outside that
business. Shared Disha passages also get a count in kb_feedback_totals, changed in the same
transaction (K12), which is all the maintenance pages see.
"""

from __future__ import annotations

import asyncio
import logging
import uuid

from app.core.ports import DocumentError, PiiRedactor, ReadDatabase, Row, WriteDatabase
from app.features.feedback import repository
from app.features.feedback.models import (
    MAX_PASSAGES,
    SUMMARY_ROWS,
    FeedbackRequest,
    FeedbackResult,
    FeedbackSummary,
    PassageTotals,
)

__all__ = ["PassageNotFoundError", "record", "summary"]

log = logging.getLogger(__name__)

# The KB runs as one worker process (kb/CLAUDE.md), so this lock makes each read-then-write
# whole: a double click can't save two first answers or count one click twice.
_ONE_AT_A_TIME = asyncio.Lock()

OTHER_LANGUAGE = "Right now notes can be written in English or Hinglish only."


class PassageNotFoundError(Exception):
    """A cited passage doesn't exist, is hidden, or belongs to another business (answered as
    404, so passage IDs can't be probed). Nothing is saved."""


def _slots(request: FeedbackRequest) -> dict[str, str | None]:
    ids: list[str | None] = [*request.chunk_ids]
    ids += [None] * (MAX_PASSAGES - len(ids))
    return {"business_id": request.business_id, **dict(zip(repository.SLOTS, ids, strict=True))}


def _change(previous: str | None, verdict: str) -> dict[str, int]:
    """How the shared counts move: a first answer adds one; a changed answer moves one."""
    helpful = (verdict == "helpful") - (previous == "helpful")
    wrong = (verdict == "wrong") - (previous == "wrong")
    return {"helpful": helpful, "wrong": wrong}


async def record(writer: WriteDatabase, redactor: PiiRedactor | None,
                 request: FeedbackRequest) -> FeedbackResult:
    """Saves the business's answer on each cited passage, all or nothing."""
    note = None
    if request.note is not None:
        if redactor is None:  # the route makes sure it is loaded when a note is sent
            raise ValueError("a note needs the personal-detail remover")
        try:
            note = (await asyncio.to_thread(redactor.redact, request.note)).text
        except DocumentError as exc:  # its own message is about files, not notes (422)
            raise DocumentError(OTHER_LANGUAGE) from exc
    async with _ONE_AT_A_TIME:
        found: list[Row] = await writer.fetch_all(
            repository.LOOKUP, _slots(request), limit=MAX_PASSAGES,
            business_id=request.business_id)
        if len(found) != len(request.chunk_ids):
            raise PassageNotFoundError
        rows = [{"business_id": request.business_id, "chunk_id": row["chunk_id"],
                 "feedback_id": str(uuid.uuid4()), "verdict": request.verdict, "note": note}
                for row in found]
        counts = [{"chunk_id": row["chunk_id"], **_change(row["previous"], request.verdict)}
                  for row in found
                  if row["owner"] is None and row["previous"] != request.verdict]
        await writer.execute_batch([(repository.SAVE, rows), (repository.COUNT, counts)],
                                   business_id=request.business_id)
    log.info("feedback saved", extra={"passages": len(rows), "counted": len(counts)})
    return FeedbackResult(saved=len(rows))


async def summary(reader: ReadDatabase) -> FeedbackSummary:
    """Shared passages with the most Wrong answers first, for the maintenance pages."""
    rows = await reader.fetch_all(repository.SUMMARY, {}, limit=SUMMARY_ROWS)
    return FeedbackSummary(passages=[PassageTotals(**row) for row in rows])
