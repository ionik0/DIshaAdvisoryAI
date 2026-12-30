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
        "key": "playbooks/problem-validation",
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
    # The title is the question in the FAQ: it is stored, embedded and searched with the text.
    assert chunk["text"].startswith("Problem validation\n\nTalk to ten customers")
    assert list(chunk["embedding"]) == pytest.approx(
        (await FakeEmbedder().embed([chunk["text"]]))[0], abs=1e-6)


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


# --- content versions by file, and retire (ANSWERS 114) ----------------------------------------


async def test_content_without_a_file_key_is_refused() -> None:
    with pytest.raises(service.IngestError, match="read from a file"):
        service.check_batch(REGISTER, [_item(key=None)], [])


async def test_the_same_file_twice_is_refused() -> None:
    with pytest.raises(service.IngestError, match="twice"):
        service.check_batch(REGISTER, [_item(), _item(title="Other")], [])


async def test_load_saves_each_passage_with_its_file_key() -> None:
    db = FakeDatabase()
    await service.load_batch(db, FakeEmbedder(), REGISTER, [_item()], [], actor="lead")
    assert {row["content_key"] for row in db.saved["kb_chunks"]} == {"playbooks/problem-validation"}


def test_a_new_version_replaces_the_old_one_by_file_even_if_the_title_changed() -> None:
    sql = repository.RETIRE_OLD_CHUNKS
    assert "content_key IN" in sql and "title" not in sql
    assert "business_id IS NULL" in sql  # founder uploads are never retired by content
    assert "status IN ('approved', 'expired')" in sql


async def test_retire_takes_one_page_offline_in_one_transaction() -> None:
    db = FakeDatabase()
    db.answers.append([3, 1])
    changed = await service.retire_item(db, "about/02-consulting-model", reviewer="lead")
    assert changed == 3
    [update, log] = db.calls
    assert update.method == log.method == "execute_batch"  # one transaction
    assert update.params == [{"content_key": "about/02-consulting-model"}]
    assert "SET status = 'retired'" in update.sql and "business_id IS NULL" in update.sql
    assert not update.sql.lstrip().startswith("DELETE")  # marked, never deleted
    row = db.saved["kb_ingest_log"][0]
    assert (row["action"], row["actor"], row["content_key"]) == (
        "retire", "lead", "about/02-consulting-model")


@pytest.mark.parametrize("key", ["", "about", "../etc/passwd", "About/X", "a/b c", "x" * 200])
async def test_retire_refuses_a_bad_key_and_changes_nothing(key: str) -> None:
    db = FakeDatabase()
    with pytest.raises(service.IngestError):
        await service.retire_item(db, key, reviewer="lead")
    assert db.calls == []


async def test_each_passage_remembers_the_model_that_made_its_vector() -> None:
    db = FakeDatabase()
    await service.load_batch(db, FakeEmbedder(), REGISTER, [_item()], [], actor="loader")
    assert db.saved["kb_chunks"][0]["embed_model"] == FakeEmbedder.version
