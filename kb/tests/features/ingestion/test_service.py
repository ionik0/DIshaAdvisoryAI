"""Ingestion: register check (K1), drafts (K2), all-or-nothing (K12), approval, expiry (K8)."""

from datetime import date
from decimal import Decimal

import pytest

from app.adapters.fake.database import FakeDatabase
from app.adapters.fake.embedder import FakeEmbedder
from app.core.vocab import Collection, Industry, Refresh, TagType
from app.features.ingestion import repository, service
from app.features.ingestion.models import Benchmark, Item, Source

pytestmark = pytest.mark.anyio

REGISTER = {
    "disha-website": Source(
        id="disha-website", name="Disha Advisory", url="https://disha-advisory-vert.vercel.app",
        licence="Disha's own content", terms_checked_on=date(2026, 12, 9), reviewer="lead",
        tag_type=TagType.DISHA_METHOD, refresh=Refresh.ON_UPDATE,
    )
}


def _item(**changes: object) -> Item:
    values = {
        "source": "disha-website", "collection": Collection.PLAYBOOKS,
        "title": "Problem validation", "published_on": date(2026, 12, 9), "country": "IN",
        "text": "Talk to ten customers before you build.\n\nWrite down what they say.",
    }
    return Item(**{**values, **changes})


def _benchmark(**changes: object) -> Benchmark:
    values = {
        "source": "disha-website", "industry": Industry.SAAS_SOFTWARE, "metric": "gross-margin",
        "value": Decimal("72.5"), "unit": "percent", "year": 2026, "geography": "IN",
        "indicative": True, "published_on": date(2026, 1, 15),
    }
    return Benchmark(**{**values, **changes})


async def test_batch_is_saved_for_review_in_one_transaction() -> None:
    db = FakeDatabase()
    result = await service.load_batch(
        db, FakeEmbedder(), REGISTER, [_item()], [_benchmark()], actor="loader"
    )
    assert (result.chunk_count, result.benchmark_count) == (1, 1)
    assert [call.method for call in db.calls] == ["execute_batch"] * 4  # one transaction
    chunk = db.saved["kb_chunks"][0]
    assert chunk["batch_id"] == result.batch_id
    assert "status" not in chunk  # the column default puts it in the review queue
    assert len(chunk["embedding"]) == 1024


async def test_unknown_source_is_refused() -> None:
    db = FakeDatabase()
    with pytest.raises(service.IngestError, match="source register"):
        await service.load_batch(db, FakeEmbedder(), REGISTER, [_item(source="blog-x")], [], "l")
    assert db.calls == []


async def test_draft_content_is_refused() -> None:
    db = FakeDatabase()
    with pytest.raises(service.IngestError, match="DRAFT"):
        await service.load_batch(db, FakeEmbedder(), REGISTER, [_item(draft=True)], [], "l")
    assert db.calls == []


async def test_failed_batch_leaves_nothing() -> None:
    db = FakeDatabase()
    db.answers.append(RuntimeError("ORA-12345 halfway"))
    with pytest.raises(RuntimeError):
        await service.load_batch(db, FakeEmbedder(), REGISTER, [_item()], [_benchmark()], "l")
    assert db.saved == {}


async def test_duplicate_benchmark_ids_are_refused() -> None:
    with pytest.raises(service.IngestError, match="twice"):
        await service.load_batch(
            FakeDatabase(), FakeEmbedder(), REGISTER, [], [_benchmark(), _benchmark()], "l"
        )


async def test_long_text_is_split_and_embedded_in_groups() -> None:
    embedder = FakeEmbedder()
    text = "\n\n".join(f"Paragraph {i}. " + "word " * 200 for i in range(40))
    result = await service.load_batch(
        FakeDatabase(), embedder, REGISTER, [_item(text=text)], [], "l"
    )
    assert result.chunk_count == 40
    assert embedder.calls == 3  # 16 + 16 + 8


async def test_approve_retires_old_versions_then_goes_live() -> None:
    db = FakeDatabase()
    await service.approve_batch(db, "b1", reviewer="lead", today=date(2026, 12, 9))
    sqls = [call.sql for call in db.calls]
    assert sqls.index(repository.RETIRE_OLD_CHUNKS) < sqls.index(repository.APPROVE_CHUNKS)
    assert db.saved["kb_ingest_log"][0]["actor"] == "lead"


async def test_hold_keeps_a_batch_from_going_live() -> None:
    db = FakeDatabase()
    await service.hold_batch(db, "b1", reviewer="lead")
    sqls = [call.sql for call in db.calls]
    assert repository.HOLD_CHUNKS in sqls and repository.HOLD_BENCHMARKS in sqls
    assert all("status = 'pending'" in sql for sql in (repository.HOLD_CHUNKS,
                                                       repository.HOLD_BENCHMARKS))
    assert db.saved["kb_ingest_log"][0]["action"] == "hold"


async def test_expiry_moves_only_live_rows_past_their_date() -> None:
    db = FakeDatabase()
    await service.expire_due(db, date(2026, 12, 9))
    assert [call.sql for call in db.calls] == [
        repository.EXPIRE_CHUNKS, repository.EXPIRE_BENCHMARKS
    ]
    assert "status = 'approved' AND valid_until < :today" in repository.EXPIRE_CHUNKS


async def test_a_figures_only_batch_needs_no_embedding_model() -> None:
    db = FakeDatabase()
    result = await service.load_batch(db, None, REGISTER, [], [_benchmark()], actor="loader")
    assert (result.chunk_count, result.benchmark_count) == (0, 1)


async def test_text_without_the_embedding_model_is_refused() -> None:
    with pytest.raises(service.IngestError, match="embedding model"):
        await service.load_batch(FakeDatabase(), None, REGISTER, [_item()], [], actor="loader")
