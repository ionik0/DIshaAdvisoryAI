"""Ingestion: the only entry point other features and the CLI use.

load_batch puts content in the review queue (status pending) in one all-or-nothing
transaction; approve_batch makes a reviewed batch live; expire_due sends expired facts back to
review. Nothing reaches retrieval without approval (K2).
"""

from __future__ import annotations

import logging
import re
import uuid
from datetime import date

from app.core.ports import Embedder, Step, WriteDatabase
from app.features.ingestion import chunking, repository
from app.features.ingestion.models import CONTENT_KEY, BatchResult, Benchmark, Item, Source

__all__ = ["EMBED_GROUP", "Benchmark", "IngestError", "Source", "approve_batch", "check_batch",
           "expire_due", "hold_batch", "load_batch", "log_step", "retire_item", "source_step",
           "split_text"]  # what other features may use

log = logging.getLogger(__name__)

EMBED_GROUP = 16  # texts per embedding call (same limit as /embed)


class IngestError(ValueError):
    """The batch was refused before anything was saved."""


def check_batch(
    register: dict[str, Source], items: list[Item], benchmarks: list[Benchmark],
) -> None:
    """Refuse drafts and unknown sources before anything is embedded or saved (K1, K2)."""
    keyless = [item.title for item in items if item.key is None]
    if keyless:  # a new version can only replace the old one when both carry the file's key
        raise IngestError(f"Content must be read from a file in content/: {keyless}")
    keys = [item.key for item in items]
    if len(keys) != len(set(keys)):
        raise IngestError("The same content file appears twice in this batch.")
    drafts = [item.title for item in items if item.draft]
    if drafts:
        raise IngestError(f"DRAFT content can't be loaded until it is confirmed: {drafts}")
    used = {item.source for item in items} | {b.source for b in benchmarks}
    unknown = sorted(used - register.keys())
    if unknown:  # K1
        raise IngestError(f"Not in the source register: {unknown}")
    ids = [b.benchmark_id for b in benchmarks]
    if len(ids) != len(set(ids)):
        raise IngestError("The same benchmark ID appears twice in this batch.")


async def load_batch(
    writer: WriteDatabase,
    embedder: Embedder | None,
    register: dict[str, Source],
    items: list[Item],
    benchmarks: list[Benchmark],
    actor: str,
) -> BatchResult:
    """Check, split, embed and save one batch for review. Saves everything or nothing (K12).
    A figures-only batch needs no embedder, so dataset loads don't load the models."""
    check_batch(register, items, benchmarks)
    if items and embedder is None:
        raise IngestError("Text content needs the embedding model.")
    batch_id = str(uuid.uuid4())

    passages = [(item, text) for item in items for text in chunking.split(item.text)]
    vectors: list[list[float]] = []
    for start in range(0, len(passages), EMBED_GROUP):
        group = passages[start : start + EMBED_GROUP]
        vectors += await embedder.embed([f"{item.title}\n\n{text}" for item, text in group])

    used = {item.source for item in items} | {b.source for b in benchmarks}
    chunk_rows = [
        repository.chunk_row(str(uuid.uuid4()), batch_id, item, text, vector)
        for (item, text), vector in zip(passages, vectors, strict=True)
    ]
    benchmark_rows = [repository.benchmark_row(batch_id, b) for b in benchmarks]
    log_row = {
        "batch_id": batch_id, "action": "load", "chunk_count": len(chunk_rows),
        "benchmark_count": len(benchmark_rows), "actor": actor,
    }
    await writer.execute_batch([
        (repository.UPSERT_SOURCE, [repository.source_row(register[s]) for s in sorted(used)]),
        (repository.INSERT_CHUNK, chunk_rows),
        (repository.INSERT_BENCHMARK, benchmark_rows),
        (repository.INSERT_LOG, [log_row]),
    ])
    log.info("batch loaded for review", extra={
        "batch_id": batch_id, "chunks": len(chunk_rows), "benchmarks": len(benchmark_rows),
    })
    return BatchResult(batch_id, len(chunk_rows), len(benchmark_rows))


async def approve_batch(writer: WriteDatabase, batch_id: str, reviewer: str, today: date) -> None:
    """Make a reviewed batch live and retire the versions it replaces, in one transaction."""
    log_row = {
        "batch_id": batch_id, "action": "approve", "chunk_count": 0, "benchmark_count": 0,
        "actor": reviewer,
    }
    steps = repository.approve_steps(batch_id, today)
    await writer.execute_batch([*steps, (repository.INSERT_LOG, [log_row])])
    log.info("batch approved", extra={"batch_id": batch_id})


async def hold_batch(writer: WriteDatabase, batch_id: str, reviewer: str) -> None:
    """Refuse a batch in review: its pending rows are held and never go live (one transaction)."""
    log_row = {
        "batch_id": batch_id, "action": "hold", "chunk_count": 0, "benchmark_count": 0,
        "actor": reviewer,
    }
    steps = repository.hold_steps(batch_id)
    await writer.execute_batch([*steps, (repository.INSERT_LOG, [log_row])])
    log.info("batch held", extra={"batch_id": batch_id})


async def retire_item(writer: WriteDatabase, key: str, reviewer: str) -> int:
    """Takes one Disha page offline (live, waiting or expired versions): its passages are marked
    retired, never deleted, in one transaction with a log row (K12). Returns how many passages
    changed; 0 when nothing of that page is in the KB. Founder uploads are never touched."""
    if not re.fullmatch(CONTENT_KEY, key):
        raise IngestError(f"Not a content file key such as about/02-consulting-model: {key!r}")
    log_row = {"batch_id": str(uuid.uuid4()), "action": "retire", "chunk_count": 0,
               "benchmark_count": 0, "actor": reviewer, "content_key": key}
    changed = await writer.execute_batch([
        (repository.RETIRE_ITEM, [{"content_key": key}]),
        (repository.INSERT_RETIRE_LOG, [log_row]),
    ])
    log.info("content retired", extra={"content_key": key, "passages": changed[0]})
    return changed[0]


async def expire_due(writer: WriteDatabase, today: date) -> None:
    """Hide live content past its valid_until and send it back to review (K8)."""
    await writer.execute_batch(repository.expire_steps(today))


def split_text(text: str) -> list[str]:
    """Passages of about 330 tokens, split where the text breaks (the same as for content)."""
    return chunking.split(text)


def source_step(source: Source) -> Step:
    """Adds or updates one source in kb_sources, as one step of a caller's transaction."""
    return (repository.UPSERT_SOURCE, [repository.source_row(source)])


def log_step(batch_id: str, action: str, chunk_count: int, actor: str) -> Step:
    """One kb_ingest_log row, as one step of a caller's transaction."""
    return (repository.INSERT_LOG, [{"batch_id": batch_id, "action": action,
                                     "chunk_count": chunk_count, "benchmark_count": 0,
                                     "actor": actor}])
