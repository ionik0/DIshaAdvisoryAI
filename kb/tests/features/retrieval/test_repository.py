"""Retrieval SQL: live rows only, private rows only for their owner, safe keyword queries."""

import datetime as dt

import pytest

from app.adapters.fake.database import FakeDatabase
from app.core.db import check_list
from app.features.retrieval import repository

TODAY = dt.date(2026, 12, 16)


@pytest.mark.parametrize("sql", [repository.MEANING_SEARCH, repository.KEYWORD_SEARCH,
                                 repository.BENCHMARKS])
def test_queries_return_only_live_rows_and_have_a_row_limit(sql: str) -> None:
    check_list(sql, 20)
    assert "status = 'approved'" in sql
    assert "valid_until >= :today" in sql


def test_chunk_queries_keep_private_rows_to_their_owner() -> None:
    for sql in (repository.MEANING_SEARCH, repository.KEYWORD_SEARCH):
        assert "(c.business_id IS NULL OR c.business_id = :business_id)" in sql
        assert "c.hidden_at IS NULL" in sql  # a deleted-but-kept business is never used


def test_keyword_terms_keep_plain_words_only() -> None:
    terms = repository.keyword_terms("What is the GST rate? x) OR NEAR((a,b)) -- ; {}%_$!")
    assert terms == "{gst} ACCUM {rate} ACCUM {near}"
    assert repository.keyword_terms("how is it?") == ""


def test_keyword_terms_are_capped_and_deduplicated() -> None:
    query = " ".join(f"word{i} word{i}" for i in range(30))
    assert repository.keyword_terms(query).count("{") == repository.MAX_TERMS


@pytest.mark.anyio
async def test_private_rows_are_not_asked_for_unless_requested() -> None:
    db = FakeDatabase()
    await repository.meaning_search(db, [0.1] * 4, "m@1", "biz1", False, TODAY)
    await repository.keyword_search(db, "{gst}", "biz1", True, TODAY)
    assert db.calls[0].params["business_id"] is None
    assert db.calls[1].params["business_id"] == "biz1"
    # The database's privacy lock is told the same business (none: shared rows only).
    assert [call.business_id for call in db.calls] == [None, "biz1"]


@pytest.mark.anyio
async def test_no_keyword_query_without_terms() -> None:
    db = FakeDatabase()
    assert await repository.keyword_search(db, "", "biz1", False, TODAY) == []
    assert db.calls == []
