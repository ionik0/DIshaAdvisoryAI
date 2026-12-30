"""A session's earlier answers, shown again in full: GET /api/sessions/{chat_id}/verdicts.
Fakes only: no real database."""

import json
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.adapters.fake.database import FakeDatabase
from app.core.config import Settings
from app.core.db import Databases, get_databases
from app.features.calculators.service import CalcResult
from app.features.consent.config import CONSENT_VERSION
from app.features.sessions.service import ChatRef, SessionOut
from app.features.verdicts import service
from app.features.verdicts.models import NewFact, Verdict
from app.main import create_app
from tests.clerk_test_keys import auth_header

OLDER = datetime(2026, 12, 22, 9, 0, tzinfo=UTC)
NEWER = datetime(2026, 12, 23, 9, 0, tzinfo=UTC)
BID, CID = "b" * 32, "c" * 32
V1, M1, V2, M2 = "1" * 32, "a" * 32, "2" * 32, "d" * 32
CHAT = ChatRef(
    chat_id=CID, business_id=BID, user_id="user_abc", messages_db="sessions",
    session=SessionOut(chat_id=CID, business_id=BID, title="Pricing", created_at=OLDER,
                       last_active_at=NEWER),
)

VERDICT = Verdict(
    verdict="viable_with_conditions", answer="Open the second outlet after hiring a manager.",
    conditions=["Keep rent under the limit"], next_steps=["Shortlist three places"],
    risks=["Weekday footfall"], assumptions=["Prices stay the same"], confidence="medium",
    summary="Founder asked about a second outlet; memory only.",
    new_facts=[NewFact(kind="city", value="Pune")],
)

MARGIN = CalcResult(
    name="gross_margin", status="ok", value=Decimal("32.50"), unit="percent",
    formula="(price - cost) / price", inputs={"price_inr": Decimal("100")},
    message="Gross margin is 32.50%.",
)


def agent_output(*results: CalcResult | None) -> str:
    """A stored agent output as save() writes it; only `calculations` matters here."""
    return json.dumps({
        "role": "cfo", "model": "openai/gpt-oss-20b", "finding": {"summary": "..."},
        "calculations": [
            {"request": {"name": "gross_margin"},
             "result": r.model_dump(mode="json") if r else None,
             "error": None if r else "cannot run"}
            for r in results
        ],
        "input_tokens": 10, "output_tokens": 5,
    })


def answer_row(verdict_id, message_id, created_at, body=None, feedback=None):
    return {"verdict_id": verdict_id, "message_id": message_id, "feedback": feedback,
            "body_json": body or VERDICT.model_dump_json(), "created_at": created_at}


@pytest.fixture
def sessions_db() -> FakeDatabase:
    return FakeDatabase()


async def answers(sessions_db, limit=50):
    return await service.answers_of_chat(Databases({"sessions": sessions_db}), CHAT, limit)


# --- the service ------------------------------------------------------------------------------


@pytest.mark.anyio
async def test_each_answer_comes_back_whole_in_two_queries(sessions_db):
    sessions_db.answers.extend([
        [answer_row(V2, M2, NEWER, feedback="helpful"), answer_row(V1, M1, OLDER)],
        [
            {"verdict_id": V1, "agent": "cfo", "output_json": agent_output(MARGIN)},
            {"verdict_id": V1, "agent": "cmo", "output_json": agent_output()},
            {"verdict_id": V2, "agent": "cmo", "output_json": agent_output()},
        ],
    ])

    out = await answers(sessions_db)

    newest, oldest = out
    assert (newest.verdict_id, newest.message_id, newest.feedback) == (V2, M2, "helpful")
    assert newest.agents == ["cmo"] and newest.calculations == []
    assert oldest.agents == ["cfo", "cmo"]
    assert oldest.verdict is not None
    assert oldest.verdict.verdict == "viable_with_conditions"
    assert oldest.verdict.conditions == ["Keep rent under the limit"]
    [calc] = oldest.calculations
    assert (calc.name, calc.value, calc.unit, calc.formula) == (
        "gross_margin", Decimal("32.50"), "percent", "(price - cost) / price")

    # Two queries for any number of answers (rule 36), both kept to this session and business.
    first, second = sessions_db.calls
    assert "WHERE chat_id = :chat_id AND business_id = :business_id" in first.sql
    assert first.params == {"chat_id": CID, "business_id": BID, "limit": 50}
    assert "a.business_id = :business_id" in second.sql
    assert "v.chat_id = :chat_id AND v.business_id = :business_id" in second.sql
    # Only the agent work of the answers on this page: from the oldest one returned, at most
    # six agents each.
    assert second.params == {"chat_id": CID, "business_id": BID, "since": OLDER, "limit": 12}


@pytest.mark.anyio
async def test_memory_fields_and_the_founders_inputs_are_not_sent(sessions_db):
    sessions_db.answers.extend([
        [answer_row(V1, M1, OLDER)],
        [{"verdict_id": V1, "agent": "cfo", "output_json": agent_output(MARGIN)}],
    ])

    [answer] = await answers(sessions_db)

    sent = answer.model_dump(mode="json")
    assert "summary" not in sent["verdict"] and "new_facts" not in sent["verdict"]
    assert "Pune" not in json.dumps(sent)
    assert "inputs" not in sent["calculations"][0]
    assert sent["calculations"][0]["value"] == "32.50"  # Decimal sent as text, not rounded


@pytest.mark.anyio
async def test_a_calculation_that_could_not_run_or_no_longer_reads_is_left_out(sessions_db):
    broken = json.dumps({"calculations": [{"result": {"name": "runway"}}]})
    sessions_db.answers.extend([
        [answer_row(V1, M1, OLDER)],
        [
            {"verdict_id": V1, "agent": "cfo", "output_json": agent_output(None, MARGIN)},
            {"verdict_id": V1, "agent": "cmo", "output_json": broken},
            {"verdict_id": V1, "agent": "cco", "output_json": "not json"},
        ],
    ])

    [answer] = await answers(sessions_db)

    assert [c.name for c in answer.calculations] == ["gross_margin"]
    assert answer.agents == ["cfo", "cmo", "cco"]


@pytest.mark.anyio
async def test_an_unreadable_stored_verdict_gives_null_not_an_error(sessions_db, caplog):
    sessions_db.answers.extend([[answer_row(V1, M1, OLDER, body='{"verdict": "maybe"}')], []])

    [answer] = await answers(sessions_db)

    assert answer.verdict is None and answer.message_id == M1
    assert "stored verdict unreadable" in caplog.text
    assert "maybe" not in caplog.text  # the stored text is not logged


@pytest.mark.anyio
async def test_an_answer_copied_into_a_branch_has_no_agents_or_numbers(sessions_db):
    sessions_db.answers.extend([[answer_row(V1, M1, OLDER)], []])  # its agent work stays behind

    [answer] = await answers(sessions_db)

    assert answer.verdict is not None
    assert answer.agents == [] and answer.calculations == []


@pytest.mark.anyio
async def test_a_session_with_no_answers_asks_once(sessions_db):
    assert await answers(sessions_db) == []
    assert len(sessions_db.calls) == 1


# --- the endpoint -----------------------------------------------------------------------------

CONSENTED = {"version": CONSENT_VERSION, "anonymised_use": False, "created_at": OLDER,
             "account_deleted_at": None}
CHAT_ROW = {"chat_id": CID, "business_id": BID, "messages_db": "sessions", "title": "Pricing",
            "created_at": OLDER, "last_active_at": NEWER}
URL = f"/api/sessions/{CID}/verdicts"


@pytest.fixture
def alpha() -> FakeDatabase:
    return FakeDatabase()


@pytest.fixture
def client(alpha, sessions_db) -> TestClient:
    app = create_app(Settings(_env_file=None, app_env="production"))
    dbs = Databases({"alpha": alpha, "sessions": sessions_db})
    app.dependency_overrides[get_databases] = lambda: dbs
    return TestClient(app, headers=auth_header())


def test_get_answers(client, alpha, sessions_db):
    alpha.answers.extend([CONSENTED, CHAT_ROW])
    sessions_db.answers.extend([
        [answer_row(V1, M1, OLDER, feedback="wrong")],
        [{"verdict_id": V1, "agent": "cfo", "output_json": agent_output(MARGIN)}],
    ])

    response = client.get(URL)

    assert response.status_code == 200
    assert response.json() == [{
        "verdict_id": V1, "message_id": M1, "feedback": "wrong",
        "verdict": {
            "verdict": "viable_with_conditions",
            "answer": "Open the second outlet after hiring a manager.",
            "conditions": ["Keep rent under the limit"], "next_steps": ["Shortlist three places"],
            "risks": ["Weekday footfall"], "assumptions": ["Prices stay the same"], "pivots": [],
            "follow_up": None, "confidence": "medium",
        },
        "agents": ["cfo"],
        "calculations": [{
            "name": "gross_margin", "status": "ok", "value": "32.50", "unit": "percent",
            "formula": "(price - cost) / price", "message": "Gross margin is 32.50%.",
        }],
    }]


def test_someone_elses_session_is_404_and_nothing_is_read(client, alpha, sessions_db):
    alpha.answers.extend([CONSENTED, None])  # the chat isn't this founder's
    response = client.get(URL)
    assert response.status_code == 404
    assert sessions_db.calls == []


@pytest.mark.parametrize("query", ["?limit=0", "?limit=101", "?limit=abc"])
def test_a_limit_out_of_range_is_422(client, alpha, query):
    alpha.answers.append(CONSENTED)
    assert client.get(URL + query).status_code == 422


def test_a_bad_session_id_is_422(client, alpha):
    alpha.answers.append(CONSENTED)
    assert client.get("/api/sessions/not-an-id/verdicts").status_code == 422


def test_sign_in_is_needed(alpha):
    app = create_app(Settings(_env_file=None, app_env="production"))
    app.dependency_overrides[get_databases] = lambda: Databases({"alpha": alpha})
    assert TestClient(app).get(URL).status_code == 401


def test_consent_is_needed(client, alpha):
    alpha.answers.append(None)  # no consent record
    assert client.get(URL).status_code == 403
