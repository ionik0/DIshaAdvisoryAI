"""Ingestion: the only entry point other features and the CLI use.

load_batch puts content in the review queue (status pending) in one all-or-nothing
transaction; approve_batch makes a reviewed batch live; expire_due sends expired facts back to
review. Nothing reaches retrieval without approval (K2); the daily job approves most changes to
official figures itself (ANSWERS 130).
"""

from __future__ import annotations

import logging
import re
import uuid
from collections.abc import Sequence
from datetime import date

from app.core.db import MAX_ROWS
from app.core.ports import Embedder, ReadDatabase, Row, Step, WriteDatabase
from app.features.ingestion import chunking, repository
from app.features.ingestion.models import CONTENT_KEY, BatchResult, Benchmark, Item, Source

__all__ = ["EMBED_GROUP", "MAX_AUTO_RETIRE", "BatchResult", "Benchmark", "IngestError", "Source",
           "approve_batch", "check_batch", "expire_due", "figure_batches", "hold_batch",
           "hold_figure", "last_figures", "load_batch", "load_figures", "log_step", "open_figures",
           "retire_figure", "retire_item", "retire_removed", "source_step",
           "split_text"]  # what other features may use

log = logging.getLogger(__name__)
FIGURE_ID = re.compile(r"bm_[a-z0-9_-]{5,117}")  # Benchmark.benchmark_id, 120 at most

EMBED_GROUP = 16  # texts per embedding call (same limit as /embed)
# A daily run retires at most this many pages whose file is gone. More means something is
# wrong (a deploy without content/, a mistyped folder), so it changes nothing and says so.
MAX_AUTO_RETIRE = 3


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

    passages = [(item, text) for item in items for text in chunking.passages(item.title, item.text)]
    vectors: list[list[float]] = []
    for start in range(0, len(passages), EMBED_GROUP):
        group = passages[start : start + EMBED_GROUP]
        vectors += await embedder.embed([text for _, text in group])

    used = {item.source for item in items} | {b.source for b in benchmarks}
    chunk_rows = [
        repository.chunk_row(str(uuid.uuid4()), batch_id, item, text, vector, embedder.version)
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


async def load_figures(
    writer: WriteDatabase, register: dict[str, Source], live: list[Benchmark],
    pending: list[list[Benchmark]], actor: str, approver: str, today: date,
    replaced: Sequence[Row] = (),
) -> list[str | None]:
    """Saves one source's new figures in one transaction (K12): `live` as an approved batch, and
    each group in `pending` as its own waiting batch. Returns the batch IDs in that order; None
    for an empty group. `replaced`: open_figures rows the source has changed since; they are
    marked retired, so they can't go live."""
    everything = live + [b for group in pending for b in group]
    check_batch(register, [], everything)
    used = sorted({b.source for b in everything})
    steps = [(repository.UPSERT_SOURCE, [repository.source_row(register[s]) for s in used])]
    if replaced:
        steps += [
            (repository.REPLACE_FIGURE, [{"benchmark_id": row["benchmark_id"],
                                          "batch_id": row["batch_id"]} for row in replaced]),
            (repository.INSERT_RETIRE_LOG, [
                _figure_log(row["batch_id"], "replace", row["benchmark_id"], approver)
                for row in replaced]),
        ]
    ids: list[str | None] = []
    for group in (live, *pending):
        batch_id = str(uuid.uuid4()) if group else None
        ids.append(batch_id)
        if batch_id is None:
            continue
        steps += [(repository.INSERT_BENCHMARK,
                   [repository.benchmark_row(batch_id, b) for b in group]),
                  (repository.INSERT_LOG, [_log_row(batch_id, "load", len(group), actor)])]
        if len(ids) == 1:  # the live group
            steps += [*repository.approve_steps(batch_id, today),
                      (repository.INSERT_LOG, [_log_row(batch_id, "approve", 0, approver)])]
    await writer.execute_batch(steps)
    log.info("figures saved", extra={"live": len(live), "waiting": len(everything) - len(live)})
    return ids


def _log_row(batch_id: str, action: str, figures: int, actor: str) -> dict[str, object]:
    return {"batch_id": batch_id, "action": action, "chunk_count": 0,
            "benchmark_count": figures, "actor": actor}


def _figure_log(batch_id: str, action: str, benchmark_id: str, actor: str) -> dict[str, object]:
    return {**_log_row(batch_id, action, 1, actor), "content_key": benchmark_id}


async def open_figures(reader: ReadDatabase, source_id: str, today: date) -> list[Row]:
    """One source's figures that are waiting or were refused, and have not expired."""
    return await reader.fetch_all(repository.OPEN_FIGURES,
                                  {"source_id": source_id, "today": today}, limit=MAX_ROWS)


def _check_figure_id(benchmark_id: str) -> None:
    if not FIGURE_ID.fullmatch(benchmark_id):
        raise IngestError(f"Not a figure ID such as bm_world-bank_2025_in_all_inflation: "
                          f"{benchmark_id!r}")


async def retire_figure(writer: WriteDatabase, benchmark_id: str, reviewer: str) -> int:
    """Takes one live figure offline: marked retired, never deleted, with a log row naming it
    (K12). Returns how many rows changed; 0 when it is not live."""
    _check_figure_id(benchmark_id)
    log_row = _figure_log(str(uuid.uuid4()), "retire", benchmark_id, reviewer)
    changed = await writer.execute_batch([
        (repository.RETIRE_FIGURE, [{"benchmark_id": benchmark_id}]),
        (repository.INSERT_RETIRE_LOG, [log_row]),
    ])
    return changed[0]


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


async def hold_figure(
    writer: WriteDatabase, batch_id: str, benchmark_id: str, reviewer: str,
) -> int:
    """Refuse one figure of a waiting batch; the others are not touched. Returns how many rows
    changed; 0 when it is not waiting in that batch."""
    _check_figure_id(benchmark_id)
    changed = await writer.execute_batch([
        (repository.HOLD_FIGURE, [{"benchmark_id": benchmark_id, "batch_id": batch_id}]),
        (repository.INSERT_RETIRE_LOG, [_figure_log(batch_id, "hold", benchmark_id, reviewer)]),
    ])
    return changed[0]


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


async def retire_removed(writer: WriteDatabase, file_keys: set[str], actor: str,
                         ) -> tuple[list[str], bool]:
    """Pages in the KB whose content file is gone: (their keys, whether they were retired).
    The files in content/ are the source of truth, so up to MAX_AUTO_RETIRE such pages are
    retired (marked, never deleted). More than that is treated as a mistake: nothing changes.
    """
    rows = await writer.fetch_all(repository.CONTENT_KEYS, {}, limit=MAX_ROWS)
    if len(rows) == MAX_ROWS:
        raise IngestError(f"More than {MAX_ROWS} pages in the KB; the check needs paging.")
    if not file_keys:
        raise IngestError("No content files were found, so nothing is compared or retired.")
    removed = sorted({row["content_key"] for row in rows} - file_keys)
    if not removed or len(removed) > MAX_AUTO_RETIRE:
        return removed, False
    for key in removed:
        await retire_item(writer, key, actor)
    return removed, True


async def figure_batches(reader: ReadDatabase, today: date) -> list[Row]:
    """Batches of figures that have not expired: source_id, batch_id, status, valid_until."""
    return await reader.fetch_all(repository.FIGURE_BATCHES, {"today": today}, limit=MAX_ROWS)


async def last_figures(reader: ReadDatabase, source_id: str) -> list[Row]:
    """One source's last accepted figures, live ones first, then newest year first."""
    return await reader.fetch_all(repository.LAST_FIGURES, {"source_id": source_id},
                                  limit=MAX_ROWS)


async def expire_due(writer: WriteDatabase, today: date) -> None:
    """Hide live content past its valid_until and send it back to review (K8)."""
    await writer.execute_batch(repository.expire_steps(today))


def split_text(title: str, text: str) -> list[str]:
    """Passages of about 330 tokens, each starting with the title (the same as for content)."""
    return chunking.passages(title, text)


def source_step(source: Source) -> Step:
    """Adds or updates one source in kb_sources, as one step of a caller's transaction."""
    return (repository.UPSERT_SOURCE, [repository.source_row(source)])


def log_step(batch_id: str, action: str, chunk_count: int, actor: str) -> Step:
    """One kb_ingest_log row, as one step of a caller's transaction."""
    return (repository.INSERT_LOG, [{"batch_id": batch_id, "action": action,
                                     "chunk_count": chunk_count, "benchmark_count": 0,
                                     "actor": actor}])
