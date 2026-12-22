"""Founder documents: read, remove personal details, check for hidden instructions, split,
embed and store a founder's file for their business only (Slice 5a).

Nothing is stored when the file looks like it holds instructions to the AI: the founder gets the
lines back, removes them and uploads again. Nobody at Disha reads private files.
"""

from __future__ import annotations

import asyncio
import logging
import re
import uuid
from datetime import date
from pathlib import PurePath

from app.core.engines import Engines, ModelsUnavailableError
from app.core.ports import DocumentError, ReadDatabase, WriteDatabase
from app.core.vocab import Refresh, TagType
from app.features.documents import repository
from app.features.documents.models import DeleteRequest, DeleteResult, UploadRequest, UploadResult
from app.features.ingestion.service import (  # ingestion's public helpers
    EMBED_GROUP,
    Source,
    log_step,
    source_step,
    split_text,
)

log = logging.getLogger(__name__)

UPLOADS = Source(
    id="founder-documents", name="Your uploaded documents",
    url="https://disha-advisory-vert.vercel.app",
    licence="The founder's own document; used only for their business",
    terms_checked_on=date(2026, 12, 19), reviewer="developer",
    tag_type=TagType.YOUR_DOCUMENTS, refresh=Refresh.ON_UPDATE,
)
"""Every founder document hangs off this one source row (kb_chunks needs a source)."""

MAX_FLAGGED = 10  # lines shown to the founder
MAX_LINE = 200  # characters per shown line

_INSTRUCTIONS = [re.compile(p, re.IGNORECASE) for p in (
    r"\b(ignore|disregard|forget|override)\b.{0,30}\b(previous|prior|above|earlier|all|your|"
    r"system)\b.{0,20}\b(instructions?|prompts?|rules?|directions?)\b",
    r"\byou are now\b",
    r"\b(system|developer)\s+(prompt|message|instructions?)\b",
    r"\bnew instructions?\s*:",
    r"\b(reveal|print|show|repeat)\b.{0,20}\b(your|the)\s+(system\s+)?(prompt|instructions)\b",
    r"\bdo not (follow|obey)\b.{0,20}\b(rules?|instructions?)\b",
    r"<\|?(im_start|im_end|system)\|?>|\[/?INST\]|###\s*(instruction|system)",
)]
"""Phrases that try to steer an AI (OWASP LLM01, indirect prompt injection)."""


class DocumentExistsError(Exception):
    """This document ID is already stored. Delete it first (delete_document) to replace it."""


def flagged_lines(text: str) -> list[str]:
    """Lines that look like instructions to the AI, shortened, at most MAX_FLAGGED."""
    found = [line.strip()[:MAX_LINE] for line in text.split("\n")
             if any(pattern.search(line) for pattern in _INSTRUCTIONS)]
    return found[:MAX_FLAGGED]


async def upload(
    reader: ReadDatabase, writer: WriteDatabase, engines: Engines, request: UploadRequest,
    today: date,
) -> UploadResult:
    if engines.reader is None or engines.redactor is None:
        raise ModelsUnavailableError("upload engines not loaded")
    if await repository.document_exists(reader, request.document_id, request.business_id):
        raise DocumentExistsError(request.document_id)

    # CPU work runs in threads so other requests are not held up (rule 37).
    data = request.file_bytes()
    if not data:
        raise DocumentError("The file is empty.")
    text = await asyncio.to_thread(engines.reader.read, request.kind, data)
    redacted = await asyncio.to_thread(engines.redactor.redact, text, request.keep_names)
    stem = PurePath(request.file_name).stem or "Document"
    title = (await asyncio.to_thread(engines.redactor.redact, stem, request.keep_names)).text[:300]
    # The file name is stored with every passage, so it is checked for instructions too.
    flagged = flagged_lines(f"{title}\n{redacted.text}")
    if flagged:
        log.info("document needs changes", extra={"document_id": request.document_id,
                                                  "flagged": len(flagged)})
        return UploadResult(document_id=request.document_id, status="needs_changes",
                            passages=0, personal_details_removed=redacted.removed,
                            flagged_lines=flagged)

    passages = split_text(title, redacted.text)
    if not passages:  # the real reader already refuses this; never store an empty document
        raise DocumentError("No text was found in the file.")
    vectors: list[list[float]] = []
    for start in range(0, len(passages), EMBED_GROUP):
        group = passages[start : start + EMBED_GROUP]
        vectors += await engines.embedder.embed(group)

    rows = [
        repository.chunk_row(str(uuid.uuid4()), UPLOADS.id, request.document_id,
                             request.business_id, title, passage, vector, request.country,
                             today)
        for passage, vector in zip(passages, vectors, strict=True)
    ]
    await writer.execute_batch([  # all or nothing (K12)
        source_step(UPLOADS),
        (repository.INSERT_PRIVATE_CHUNK, rows),
        log_step(request.document_id, "upload", len(rows), "founder"),
    ], business_id=request.business_id)
    log.info("document loaded", extra={"document_id": request.document_id,
                                       "passages": len(rows)})
    return UploadResult(document_id=request.document_id, status="loaded", passages=len(rows),
                        personal_details_removed=redacted.removed, flagged_lines=[])


async def delete_document(writer: WriteDatabase, request: DeleteRequest) -> DeleteResult:
    """The founder removed one file: its passages and the feedback on them are deleted for good,
    in one transaction with a log row (IDs only). Calling it again deletes nothing more. The
    backend deletes its own copy of the original (its uploads feature)."""
    key = {"document_id": request.document_id, "business_id": request.business_id}
    count = await writer.fetch_one(repository.COUNT_DOCUMENT, key,
                                   business_id=request.business_id)
    passages = int(count["passages"]) if count else 0
    changed = await writer.execute_batch([
        (repository.DELETE_DOCUMENT_FEEDBACK, [key]),
        (repository.DELETE_DOCUMENT, [key]),
        log_step(request.document_id, "delete", passages, "founder"),
    ], business_id=request.business_id)
    log.info("document deleted", extra={"document_id": request.document_id,
                                        "passages": changed[1], "feedback": changed[0]})
    return DeleteResult(document_id=request.document_id, passages=changed[1],
                        feedback=changed[0])
