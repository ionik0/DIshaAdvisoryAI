"""retrieve(): searches, gate, token cap, labels and figures, with fakes only (K17)."""

import asyncio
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
from app.features.retrieval.shared import SharedWork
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
    assert passage.label == "[Web: inc42.com (retrieved), Dec 2026, not confirmed]"
    assert passage.source.retrieved == TODAY


async def test_the_candidate_count_limits_both_searches() -> None:
    db = FakeDatabase()
    await service.retrieve(db, FakeEmbedder(), FakeReranker(), request(), "r", TODAY,
                           candidates=10)
    assert [c.params["limit"] for c in db.calls if "kb_chunks" in c.sql] == [10, 10]


async def together(db: FakeDatabase, web: FakeWebSearch, requests: list[RetrieveRequest]):
    """The same moment, like the board's one call per executive."""
    shared, reranker = SharedWork(), FakeReranker()
    fallback = WebFallback(web, daily_cap=33)
    results = await asyncio.gather(*(
        service.retrieve(db, FakeEmbedder(), reranker, req, "r", TODAY, fallback, shared=shared)
        for req in requests))
    return results, reranker


def for_role(role: str, **fields) -> RetrieveRequest:
    return request(**fields).model_copy(update={"agent_role": role})


async def test_six_executives_asking_together_use_one_search_and_one_web_search() -> None:
    web = FakeWebSearch([WebResult("https://rbi.org.in/a", "t", "how to price a saas product")])
    db = FakeDatabase()
    roles = ("cmo", "cfo", "funding_finder", "ceo", "coo", "cco")
    results, reranker = await together(db, web, [for_role(role) for role in roles])
    assert len(web.queries) == 1
    assert len(db.calls) == 3  # meaning, keyword, figures: once, not six times
    assert reranker.calls == 1
    assert all(result.found for result in results)


async def test_a_shared_search_is_still_ordered_for_each_executive() -> None:
    db = FakeDatabase()
    text = "how to price a saas product"
    db.answers.extend([[chunk("money", text, agent_roles=",cfo,"),
                        chunk("ads", text, agent_roles=",cmo,")], []])
    (cfo, cmo), _ = await together(db, FakeWebSearch([]), [for_role("cfo"), for_role("cmo")])
    assert cfo.passages[0].chunk_id == "money"
    assert cmo.passages[0].chunk_id == "ads"


@pytest.mark.parametrize("other", [
    {"business_id": "biz2"}, {"include_private": True}, {"query": "another question"},
])
async def test_a_search_is_never_shared_across_businesses_or_access(other: dict) -> None:
    db = FakeDatabase()
    second = request().model_copy(update=other)
    await together(db, FakeWebSearch([]), [request(), second])
    assert len(db.calls) == 6  # two full searches


async def test_a_caller_that_gives_up_does_not_stop_the_search_for_the_others() -> None:
    shared, release, runs = SharedWork(), asyncio.Event(), []

    async def work() -> str:
        runs.append(1)
        await release.wait()
        return "done"

    first = asyncio.create_task(shared.run("k", work))
    await asyncio.sleep(0)
    first.cancel()
    retry = asyncio.create_task(shared.run("k", work))
    await asyncio.sleep(0)
    release.set()
    assert await retry == "done"
    assert len(runs) == 1
    await shared.run("k", work)  # nothing is kept after the search ends
    assert len(runs) == 2


async def test_a_failed_search_fails_every_waiting_call_and_is_tried_again_next_time() -> None:
    shared, runs = SharedWork(), []

    async def broken() -> None:
        runs.append(1)
        raise ValueError("no")

    results = await asyncio.gather(*(shared.run("k", broken) for _ in range(2)),
                                   return_exceptions=True)
    assert [type(r) for r in results] == [ValueError, ValueError]
    assert len(runs) == 1
    with pytest.raises(ValueError):
        await shared.run("k", broken)
    assert len(runs) == 2


async def test_figures_are_sent_rounded_as_people_write_them() -> None:
    db = FakeDatabase()
    db.answers.extend([[], [], [{**benchmark("inflation"), "value": "2.3988"}]])
    result = await run(db, request("what is inflation", profile={"country": "IN"}))
    assert (result.benchmarks[0].value, result.benchmarks[0].unit) == ("2.4", "percent")


async def test_meaning_search_uses_only_vectors_of_the_loaded_model() -> None:
    db = FakeDatabase()
    await run(db, request())
    [search] = [c for c in db.calls if "VECTOR_DISTANCE" in c.sql]
    assert "c.embed_model = :embed_model" in search.sql
    assert search.params["embed_model"] == FakeEmbedder.version


async def test_each_search_logs_its_steps_and_best_score_once(caplog) -> None:
    caplog.set_level(logging.INFO)
    db = FakeDatabase()
    db.answers.extend([[chunk("a", "price your saas product on value")], []])
    await run(db, request())
    [line] = [r for r in caplog.records if r.getMessage() == "search"]
    assert min(line.embed_ms, line.db_ms, line.rerank_ms, line.web_ms) >= 0
    assert 0.1 <= line.best_score <= 1 and line.passed == 1 and line.web_pages == 0
    assert line.embed_model == FakeEmbedder.version

    caplog.clear()
    await run(FakeDatabase(), request())  # nothing found at all
    [line] = [r for r in caplog.records if r.getMessage() == "search"]
    assert line.best_score is None and line.passed == 0
