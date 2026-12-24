"""Quick questions (feature 4): one short question answered by the KB's POST /ask, using one
quick task from the plan. Fakes only: no real database, KB or model."""

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.adapters.fake.counters import FakeCounters
from app.adapters.fake.database import FakeDatabase
from app.adapters.fake.knowledge import FakeKnowledgeBase
from app.adapters.fake.redactor import FakeRedactor
from app.core.config import Settings
from app.core.counters import get_counters
from app.core.db import Databases, get_databases
from app.core.ports import (
    KbAnswer,
    KbCitation,
    KnowledgeBaseBusyError,
    KnowledgeBaseError,
    KnowledgeBaseLimitError,
)
from app.core.security import ApiError
from app.features.agents.service import get_redactor
from app.features.billing.service import FREE, active_plan
from app.features.consent.config import CONSENT_VERSION
from app.features.knowledge.service import get_knowledge
from app.features.quick_questions import service
from app.features.users.service import CurrentUser
from app.main import create_app
from tests.clerk_test_keys import auth_header

WHEN = datetime(2026, 12, 23, 9, 0, tzinfo=UTC)
ME = CurrentUser(user_id="user_abc")
BID = "b" * 32
QUESTION = "I am Asha Rao. Do I need GST registration for a chai stall?"
BUSINESS_ROW = {
    "business_id": BID, "name": "Kulhad Co.", "industry": "food-beverage",
    "business_size": "micro", "team_size": Decimal(2), "capital_inr": None, "users_count": None,
    "paying_users": None, "created_at": WHEN,
}
CONSENTED = {"version": CONSENT_VERSION, "anonymised_use": False, "created_at": WHEN}
URL = f"/api/businesses/{BID}/quick-questions"


class World:
    def __init__(self):
        self.alpha = FakeDatabase()
        self.databases = Databases({"alpha": self.alpha})
        self.counters = FakeCounters()
        self.kb = FakeKnowledgeBase()
        self.redactor = FakeRedactor({"Asha Rao": "<PERSON>"})

    async def ask(self, kb="fake", question=QUESTION):
        return await service.ask(
            self.databases, self.counters, self.kb if kb == "fake" else None, self.redactor, ME,
            FREE, BID, question, fair_sessions=10, fair_tasks=30,
        )

    def quota_taken(self) -> bool:
        return any("allowance_usage" in c.sql and c.sql.lstrip().startswith("MERGE")
                   for c in self.alpha.calls)

    def refunded(self) -> bool:
        return any(c.sql.startswith("UPDATE allowance_usage") for c in self.alpha.calls)


@pytest.fixture
def world() -> World:
    return World()


# --- the service ------------------------------------------------------------------------------


@pytest.mark.anyio
async def test_a_question_is_answered_from_the_kb_and_uses_one_quick_task(world):
    world.alpha.answers.extend([BUSINESS_ROW, 1])  # the business, then the quick task taken

    out = await world.ask()

    assert out.kind == "sources"
    assert out.citations[0].url == "https://example.org/guide"
    [call] = world.kb.ask_calls
    assert call.query == "I am <PERSON>. Do I need GST registration for a chai stall?"
    assert call.business_id == BID
    assert (call.profile.plan, call.profile.industry, call.profile.size) == \
        ("free", "food-beverage", "micro")
    assert world.quota_taken() and not world.refunded()


@pytest.mark.anyio
async def test_the_business_must_be_the_founders(world):
    world.alpha.answers.append(None)  # not theirs, or no such business
    with pytest.raises(ApiError) as caught:
        await world.ask()
    assert caught.value.status == 404
    assert world.kb.ask_calls == [] and not world.quota_taken()


@pytest.mark.anyio
async def test_the_business_query_filters_by_owner(world):
    world.alpha.answers.extend([BUSINESS_ROW, 1])
    await world.ask()
    read = world.alpha.calls[0]
    assert "user_id = :user_id" in read.sql and read.params["user_id"] == "user_abc"


@pytest.mark.anyio
async def test_without_a_kb_it_is_503_and_no_quick_task_is_used(world):
    world.alpha.answers.append(BUSINESS_ROW)
    with pytest.raises(ApiError) as caught:
        await world.ask(kb=None)
    assert caught.value.status == 503
    assert not world.quota_taken()


@pytest.mark.anyio
async def test_another_language_is_422_and_no_quick_task_is_used(world):
    world.redactor.foreign = ("SAMPLE-FR",)
    world.alpha.answers.append(BUSINESS_ROW)
    with pytest.raises(ApiError) as caught:
        await world.ask(question="SAMPLE-FR Comment augmenter mes ventes?")
    assert (caught.value.status, caught.value.code) == (422, "other_language")
    assert world.kb.ask_calls == [] and not world.quota_taken()


@pytest.mark.anyio
async def test_no_quick_task_left_is_429_before_the_kb(world):
    world.alpha.answers.extend([BUSINESS_ROW, 0])  # the MERGE added nothing: limit reached
    with pytest.raises(ApiError) as caught:
        await world.ask()
    assert caught.value.status == 429
    assert world.kb.ask_calls == []


@pytest.mark.anyio
@pytest.mark.parametrize(("error", "status", "code"), [
    (KnowledgeBaseLimitError("kb 429"), 429, "quick_limit"),
    (KnowledgeBaseBusyError("kb 503"), 503, "quick_busy"),
    (KnowledgeBaseError("kb unreachable"), 503, "quick_unavailable"),
])
async def test_kb_problems_give_the_quick_task_back(world, error, status, code):
    world.alpha.answers.extend([BUSINESS_ROW, 1])
    world.kb.ask_answers.append(error)
    with pytest.raises(ApiError) as caught:
        await world.ask()
    assert (caught.value.status, caught.value.code) == (status, code)
    assert world.refunded()


@pytest.mark.anyio
async def test_an_unexpected_error_still_gives_the_quick_task_back(world):
    world.alpha.answers.extend([BUSINESS_ROW, 1])
    world.kb.ask_answers.append(RuntimeError("bug"))
    with pytest.raises(RuntimeError):
        await world.ask()
    assert world.refunded()


@pytest.mark.anyio
async def test_the_fixed_reply_is_shown_and_costs_no_quick_task(world):
    world.alpha.answers.extend([BUSINESS_ROW, 1])
    world.kb.ask_answers.append(KbAnswer(kind="fixed", answer="SAMPLE fixed reply."))
    out = await world.ask()
    assert (out.kind, out.citations) == ("fixed", [])
    assert world.refunded()


@pytest.mark.anyio
async def test_general_guidance_uses_the_quick_task(world):
    world.alpha.answers.extend([BUSINESS_ROW, 1])
    world.kb.ask_answers.append(KbAnswer(kind="general", answer="SAMPLE general guidance."))
    out = await world.ask()
    assert out.kind == "general"
    assert not world.refunded()


@pytest.mark.anyio
async def test_the_log_holds_no_question_or_answer(world, caplog):
    world.alpha.answers.extend([BUSINESS_ROW, 1])
    world.kb.ask_answers.append(KbAnswer(kind="sources", answer="SAMPLE secret answer",
                                         citations=(KbCitation("[G: S]", "S", ""),)))
    with caplog.at_level("INFO"):
        await world.ask()
    [record] = [r for r in caplog.records if r.getMessage() == "quick question"]
    assert (record.kind, record.citations) == ("sources", 1)
    assert "Asha" not in caplog.text and "GST" not in caplog.text and "secret" not in caplog.text


# --- the endpoint -----------------------------------------------------------------------------


@pytest.fixture
def client(world) -> TestClient:
    app = create_app(Settings(_env_file=None, app_env="production"))
    app.dependency_overrides[get_databases] = lambda: world.databases
    app.dependency_overrides[get_counters] = lambda: world.counters
    app.dependency_overrides[get_knowledge] = lambda: world.kb
    app.dependency_overrides[get_redactor] = lambda: world.redactor
    app.dependency_overrides[active_plan] = lambda: FREE
    return TestClient(app, headers=auth_header())


def test_post_quick_question(client, world):
    world.alpha.answers.extend([CONSENTED, BUSINESS_ROW, 1])
    response = client.post(URL, json={"question": QUESTION})
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"kind", "answer", "citations"}  # nothing else is sent
    assert body["citations"] == [{"label": "[Guides: SAMPLE]", "name": "SAMPLE guide",
                                  "url": "https://example.org/guide"}]


def test_someone_elses_business_is_404(client, world):
    world.alpha.answers.extend([CONSENTED, None])
    response = client.post(URL, json={"question": QUESTION})
    assert response.status_code == 404
    assert world.kb.ask_calls == []


@pytest.mark.parametrize("body", [
    {},
    {"question": ""},
    {"question": "   "},
    {"question": "x" * 2001},
    {"question": "ok", "business_id": "c" * 32},  # the browser can't choose another business
])
def test_bad_input_is_422(client, world, body):
    world.alpha.answers.append(CONSENTED)
    response = client.post(URL, json=body)
    assert response.status_code == 422
    assert "x" * 50 not in response.text  # the submitted text is not echoed back
    assert world.kb.ask_calls == []


@pytest.mark.parametrize("business_id", ["not-an-id", BID.upper(), "b" * 31])
def test_bad_business_ids_are_422(client, world, business_id):
    world.alpha.answers.append(CONSENTED)
    response = client.post(f"/api/businesses/{business_id}/quick-questions",
                           json={"question": "ok"})
    assert response.status_code == 422


def test_kb_cap_reached_is_429_with_our_own_message(client, world):
    world.alpha.answers.extend([CONSENTED, BUSINESS_ROW, 1])
    world.kb.ask_answers.append(KnowledgeBaseLimitError("kb 429"))
    response = client.post(URL, json={"question": QUESTION})
    assert response.status_code == 429
    assert response.json()["detail"] == \
        "Quick questions have reached today's limit. Please try again tomorrow."


def test_sign_in_is_needed(world):
    app = create_app(Settings(_env_file=None, app_env="production"))
    app.dependency_overrides[get_databases] = lambda: world.databases
    response = TestClient(app).post(URL, json={"question": QUESTION})
    assert response.status_code == 401


def test_consent_is_needed(client, world):
    world.alpha.answers.append(None)  # no consent record
    response = client.post(URL, json={"question": QUESTION})
    assert response.status_code == 403
    assert world.kb.ask_calls == []
