"""retrieve(): searches, gate, token cap, labels and figures, with fakes only (K17)."""

import datetime as dt
import logging

import pytest

from app.adapters.fake.database import FakeDatabase
from app.adapters.fake.embedder import FakeEmbedder
from app.adapters.fake.reranker import FakeReranker
from app.adapters.fake.web import FakeWebSearch
from app.core.ports import WebResult
from app.features.retrieval import service
from app.features.retrieval.models import RetrieveRequest
from app.features.websearch.service import WebFallback
from tests.features.retrieval.rows import benchmark, chunk

TODAY = dt.date(2026, 12, 16)
pytestmark = pytest.mark.anyio


def request(query: str = "how to price a saas product", **fields) -> RetrieveRequest:
    return RetrieveRequest(query=query, agent_role="cfo", business_id="biz1", **fields)


async def run(db: FakeDatabase, req: RetrieveRequest):
    return await service.retrieve(db, FakeEmbedder(), FakeReranker(), req, "req1", TODAY)


async def test_returns_cited_passages_that_pass_the_gate() -> None:
    db = FakeDatabase()
    db.answers.extend([
        [chunk("a", "price your saas product on value"), chunk("b", "hiring staff")],
        [chunk("a", "price your saas product on value")],
    ])
    result = await run(db, request())
    assert result.found
    assert [p.chunk_id for p in result.passages] == ["a"]
    assert result.passages[0].label == "[Disha Method: Disha Advisory, Dec 2026]"
    assert result.passages[0].source_type == "kb"
    assert result.total_tokens == 8


async def test_nothing_passes_the_gate_means_not_found() -> None:
    db = FakeDatabase()
    db.answers.extend([[chunk("a", "unrelated text about weather")], []])
    result = await run(db, request())
    assert not result.found
    assert result.passages == []


async def test_top_k_and_token_cap_are_respected() -> None:
    long_text = "price saas product " + "word " * 600  # about 800 tokens
    rows = [chunk(f"c{i}", long_text) for i in range(4)]
    db = FakeDatabase()
    db.answers.extend([rows, []])
    result = await run(db, request(top_k=5))
    assert len(result.passages) == 1
    assert result.total_tokens <= 1000


async def test_scenarios_are_always_labelled_as_illustrative() -> None:
    db = FakeDatabase()
    db.answers.extend([[chunk("s", "price saas product", collection="scenarios")], []])
    result = await run(db, request())
    assert result.passages[0].label.startswith("[Illustrative Scenario:")


async def test_figures_come_from_benchmarks_only_for_the_founders_industry() -> None:
    db = FakeDatabase()
    db.answers.extend([[], [], [benchmark("gross-margin"), benchmark("churn-rate")]])
    req = request("what gross margin is normal", profile={"industry": "saas-software",
                                                          "country": "IN"})
    result = await run(db, req)
    assert [f.metric for f in result.benchmarks] == ["gross-margin"]
    assert result.benchmarks[0].label == "[Benchmark figures: Damodaran, Dec 2026]"
    assert db.calls[-1].params["industry"] == "saas-software"


async def test_no_benchmark_query_when_turned_off() -> None:
    db = FakeDatabase()
    await run(db, request(include_benchmarks=False, profile={"industry": "fintech"}))
    assert all("kb_benchmarks" not in call.sql for call in db.calls)


async def test_without_an_industry_only_all_industry_figures_are_asked_for() -> None:
    db = FakeDatabase()
    db.answers.extend([[], [], [benchmark("inflation")]])
    result = await run(db, request("what is inflation in india", profile={"country": "IN"}))
    assert db.calls[-1].params["industry"] is None  # IN (NULL, 'all') matches only 'all'
    assert "IN (:industry, 'all')" in db.calls[-1].sql
    assert [f.metric for f in result.benchmarks] == ["inflation"]


async def test_the_question_is_never_logged(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)
    db = FakeDatabase()
    await run(db, request("my secret revenue is 42 lakh"))
    assert "secret" not in caplog.text
    assert all("secret" not in str(r.__dict__) for r in caplog.records)


async def test_web_fallback_runs_only_when_the_kb_has_nothing() -> None:
    web = FakeWebSearch([WebResult("https://inc42.com/a", "t", "how to price a saas product")])
    fallback = WebFallback(web, daily_cap=33)

    db = FakeDatabase()
    db.answers.extend([[chunk("a", "price your saas product on value")], []])
    await service.retrieve(db, FakeEmbedder(), FakeReranker(), request(), "r", TODAY, fallback)
    assert web.queries == []

    db = FakeDatabase()
    result = await service.retrieve(db, FakeEmbedder(), FakeReranker(), request(), "r", TODAY,
                                    fallback)
    passage = result.passages[0]
    assert result.found
    assert passage.source_type == "web"
    assert passage.indicative
    assert passage.label == "[Web: inc42.com, retrieved Dec 2026, not confirmed]"
    assert passage.source.retrieved == TODAY


async def test_the_candidate_count_limits_both_searches() -> None:
    db = FakeDatabase()
    await service.retrieve(db, FakeEmbedder(), FakeReranker(), request(), "r", TODAY,
                           candidates=10)
    assert [c.params["limit"] for c in db.calls if "kb_chunks" in c.sql] == [10, 10]

