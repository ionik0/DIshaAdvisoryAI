"""POST /api/sessions/{chat_id}/ask: checks before the stream, then server-sent events."""

import json
from datetime import UTC, datetime
from decimal import Decimal

import pytest
import httpx
from fastapi.testclient import TestClient

from app.adapters.fake.counters import FakeCounters
from app.adapters.fake.database import FakeDatabase
from app.adapters.fake.knowledge import FakeKnowledgeBase
from app.adapters.fake.llm import FakeLLM
from app.adapters.fake.redactor import FakeRedactor
from app.adapters.kb_client.client import KbClient
from app.core.logging import configure_logging
from app.core.config import Settings
from app.core.counters import get_counters
from app.core.db import Databases, get_databases
from app.features.agents.service import get_llm, get_redactor
from app.features.billing.service import FREE, ActivePlan, active_plan
from app.features.consent.config import CONSENT_VERSION
from app.features.knowledge.service import get_knowledge
from app.features.plans.service import get_plan
from app.main import create_app
from tests.clerk_test_keys import auth_header

WHEN = datetime(2026, 12, 3, 9, 0, tzinfo=UTC)
CONSENTED = {"version": CONSENT_VERSION, "anonymised_use": False, "created_at": WHEN}
BID, CID = "b" * 32, "c" * 32
CHAT_ROW = {"chat_id": CID, "business_id": BID, "messages_db": "sessions", "title": "Pricing",
            "created_at": WHEN, "last_active_at": WHEN}
BUSINESS_ROW = {
    "business_id": BID, "name": "Kulhad Co.", "industry": "food-beverage",
    "business_size": "micro", "team_size": Decimal(2), "capital_inr": None, "users_count": None,
    "paying_users": None, "created_at": WHEN,
}
URL = f"/api/sessions/{CID}/ask"


class Fakes:
    def __init__(self):
        self.alpha, self.sessions_db = FakeDatabase(), FakeDatabase()
        self.llm, self.counters = FakeLLM(), FakeCounters()


@pytest.fixture
def fakes() -> Fakes:
    return Fakes()


@pytest.fixture
def client(fakes) -> TestClient:
    app = create_app(Settings(_env_file=None, app_env="production"))
    dbs = Databases({"alpha": fakes.alpha, "sessions": fakes.sessions_db})
    app.dependency_overrides[get_databases] = lambda: dbs
    app.dependency_overrides[get_counters] = lambda: fakes.counters
    app.dependency_overrides[get_llm] = lambda: fakes.llm
    app.dependency_overrides[get_redactor] = lambda: FakeRedactor()
    app.dependency_overrides[active_plan] = lambda: FREE  # reading the plan: tests/.../billing
    return TestClient(app, headers=auth_header())


def test_ask_streams_progress_and_the_verdict(client, fakes):
    fakes.alpha.answers.extend([CONSENTED, CHAT_ROW, 1, BUSINESS_ROW])  # consent, chat, quota
    def message(seq, role):
        return {"message_id": str(seq) * 32, "seq": seq, "role": role, "content": "x",
                "created_at": WHEN}

    fakes.sessions_db.answers.extend(
        [[], [], 1, message(1, "founder"), 1, message(2, "board")]  # messages, summaries, saves
    )
    fakes.llm.answers.extend([
        json.dumps({"executives": [], "clarifying_question": None}),
        json.dumps({"verdict": "viable", "answer": "Yes, test it first.", "conditions": [],
                    "next_steps": [], "risks": [], "assumptions": [], "pivots": [],
                    "follow_up": None, "confidence": "low"}),
    ])

    response = client.post(URL, json={"question": "Should I sell chai at college fests?"})

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert "event: status" in response.text
    assert "event: verdict" in response.text
    assert '"answer": "Yes, test it first."' in response.text


def test_ask_searches_the_knowledge_base_when_it_is_set_up(client, fakes):
    kb = FakeKnowledgeBase()
    client.app.dependency_overrides[get_knowledge] = lambda: kb
    fakes.alpha.answers.extend([CONSENTED, CHAT_ROW, 1, BUSINESS_ROW])
    def message(seq, role):
        return {"message_id": str(seq) * 32, "seq": seq, "role": role, "content": "x",
                "created_at": WHEN}

    fakes.sessions_db.answers.extend(
        [[], [], 1, message(1, "founder"), 1, message(2, "board")]
    )
    fakes.llm.answers.extend([
        json.dumps({"executives": ["cmo"], "clarifying_question": None,
                    "kb_query": "Selling chai at college fests"}),
        json.dumps({"summary": "Fine.", "points": [], "risks": [], "calculations": [],
                    "questions_for_founder": [], "confidence": "low"}),
        json.dumps({"verdict": "viable", "answer": "Yes, test it first.", "conditions": [],
                    "next_steps": [], "risks": [], "assumptions": [], "pivots": [],
                    "follow_up": None, "confidence": "low"}),
    ])

    response = client.post(URL, json={"question": "Should I sell chai at college fests?"})

    assert response.status_code == 200
    assert '"step": "searching"' in response.text and "event: verdict" in response.text
    assert [(c.query, c.agent_role) for c in kb.calls] == [("Selling chai at college fests", "cmo")]


def test_boardroom_trace_follows_the_kb_call_and_model_logs(client, fakes, capsys):
    configure_logging("INFO", json_lines=True)
    kb_traces = []

    def reply(request):
        kb_traces.append(request.headers["X-Disha-Trace-ID"])
        return httpx.Response(200, json={"passages": [], "benchmarks": []})

    http = httpx.AsyncClient(transport=httpx.MockTransport(reply), base_url="https://kb.test")
    kb = KbClient("https://kb.test", "synthetic-key", 1, http)
    client.app.dependency_overrides[get_knowledge] = lambda: kb
    fakes.alpha.answers.extend([CONSENTED, CHAT_ROW, 1, BUSINESS_ROW])
    fakes.sessions_db.answers.extend([
        [], [], 1, {"message_id": "1" * 32, "seq": 1, "role": "founder",
                    "content": "x", "created_at": WHEN},
        1, {"message_id": "2" * 32, "seq": 2, "role": "board",
            "content": "x", "created_at": WHEN},
    ])
    fakes.llm.answers.extend([
        json.dumps({"executives": ["cmo"], "clarifying_question": None, "kb_query": "Test pricing"}),
        json.dumps({"summary": "Test cautiously.", "points": [], "risks": [], "calculations": [],
                    "questions_for_founder": [], "confidence": "low"}),
        json.dumps({"verdict": "viable", "answer": "Start with a small trial.", "confidence": "low"}),
    ])
    result = client.post(URL, json={"question": "Private sample question."})
    trace = result.headers["X-Request-ID"]
    assert result.status_code == 200 and "event: verdict" in result.text
    assert kb_traces == [trace]
    log_text = capsys.readouterr().err
    events = [json.loads(line) for line in log_text.splitlines() if line.startswith("{")]
    relevant = [event for event in events if event["msg"] in {
        "kb call", "model call completed", "board outcome",
    }]
    assert len(relevant) == 5 and all(event["trace_id"] == trace for event in relevant)
    assert "Private sample question." not in log_text and "Start with a small trial." not in log_text


def test_someone_elses_session_is_404_and_no_quota_is_used(client, fakes):
    fakes.alpha.answers.extend([CONSENTED, None])
    response = client.post(URL, json={"question": "Q?"})
    assert (response.status_code, response.json()["code"]) == (404, "not_found")
    assert not any(c.sql.startswith("MERGE INTO allowance_usage") for c in fakes.alpha.calls)
    assert fakes.llm.calls == []


def test_another_language_is_422_and_no_quota_is_used(client, fakes):
    # ANSWERS 110: refused before the quota and before any model, like the KB.
    client.app.dependency_overrides[get_redactor] = lambda: FakeRedactor(foreign=("SAMPLE-FR",))
    fakes.alpha.answers.extend([CONSENTED, CHAT_ROW])
    response = client.post(URL, json={"question": "SAMPLE-FR Comment augmenter mes ventes?"})
    assert (response.status_code, response.json()["code"]) == (422, "other_language")
    assert response.json()["detail"] == \
        "Right now only questions in English and Hinglish can be answered."
    assert "Comment" not in response.text  # the question is not echoed back
    assert not any(c.sql.startswith("MERGE INTO allowance_usage") for c in fakes.alpha.calls)
    assert fakes.llm.calls == []


def test_week_used_up_is_429_before_any_model_call(client, fakes):
    fakes.alpha.answers.extend([CONSENTED, CHAT_ROW, 0])  # the MERGE added nothing
    response = client.post(URL, json={"question": "Q?"})
    assert (response.status_code, response.json()["code"]) == (429, "allowance_used")
    assert "retry-after" in response.headers
    assert fakes.llm.calls == []


@pytest.mark.parametrize(
    "body", [{"question": ""}, {"question": "   "}, {"question": "x" * 2001},
             {"question": "ok", "plan": "pro_yearly"}, {"question": "ok", "use_token": "x"}, {}]
)
def test_bad_input_is_422(client, fakes, body):
    fakes.alpha.answers.append(CONSENTED)
    assert client.post(URL, json=body).status_code == 422
    assert fakes.llm.calls == []


def test_a_token_is_taken_only_when_asked_for(client, fakes):
    fakes.alpha.answers.extend([CONSENTED, CHAT_ROW, None])  # no token of this type
    response = client.post(URL, json={"question": "Q?", "use_token": "free_board"})
    assert (response.status_code, response.json()["code"]) == (403, "no_token")
    assert not any(c.sql.startswith("MERGE") for c in fakes.alpha.calls)
    assert fakes.llm.calls == []


def test_a_token_runs_its_own_board_so_its_models_are_checked_first(client, fakes):
    fakes.alpha.answers.extend([CONSENTED, CHAT_ROW])
    response = client.post(URL, json={"question": "Q?", "use_token": "pro_board"})
    # Pro's models are not approved yet: refused before the token is touched.
    assert (response.status_code, response.json()["code"]) == (503, "board_unavailable")
    assert not any("tokens_used" in c.sql for c in fakes.alpha.calls)


def test_malformed_session_id_is_422(client, fakes):
    fakes.alpha.answers.append(CONSENTED)
    assert client.post("/api/sessions/nope/ask", json={"question": "Q?"}).status_code == 422


def test_no_model_api_is_503_before_the_quota(fakes):
    app = create_app(
        Settings(_env_file=None, app_env="development", groq_api_key="", bedrock_api_key="")
    )
    app.dependency_overrides[get_databases] = lambda: Databases({"alpha": fakes.alpha})
    app.dependency_overrides[get_counters] = lambda: fakes.counters
    fakes.alpha.answers.append(CONSENTED)
    with TestClient(app, headers=auth_header()) as client:  # startup: no key, no model client
        response = client.post(URL, json={"question": "Q?"})
    assert response.status_code == 503
    assert not any(c.sql.startswith("MERGE") for c in fakes.alpha.calls)


def test_free_plan_needs_no_spending_check(client, fakes):
    fakes.alpha.answers.extend([CONSENTED, CHAT_ROW, 0])
    client.post(URL, json={"question": "Q?"})
    assert not any("daily_spend" in c.sql for c in fakes.alpha.calls)


def test_paid_models_over_the_daily_limit_are_503_before_the_quota(fakes, monkeypatch):
    # A made-up paid price for the Free models, only in this test.
    from app.features.usage import service as usage
    from app.features.usage.models import ModelPrice

    paid = ModelPrice(input_per_million_usd=Decimal(1), output_per_million_usd=Decimal(5))
    monkeypatch.setitem(usage.PRICES, "openai/gpt-oss-20b", paid)
    app = create_app(Settings(_env_file=None, app_env="production", daily_spend_limit_usd=5))
    app.dependency_overrides[get_databases] = lambda: Databases({"alpha": fakes.alpha})
    app.dependency_overrides[get_counters] = lambda: fakes.counters
    app.dependency_overrides[get_llm] = lambda: fakes.llm
    app.dependency_overrides[active_plan] = lambda: FREE
    fakes.alpha.answers.extend([CONSENTED, CHAT_ROW, {"cost_usd": Decimal("5.20")}])

    response = TestClient(app, headers=auth_header()).post(URL, json={"question": "Q?"})

    assert (response.status_code, response.json()["code"]) == (503, "board_unavailable")
    assert "retry-after" in response.headers
    assert not any(c.sql.startswith("MERGE INTO allowance_usage") for c in fakes.alpha.calls)
    assert fakes.llm.calls == []


def test_plan_without_an_approved_model_is_503_before_the_quota(client, fakes):
    pro = ActivePlan(plan=get_plan("pro_monthly"), started_at=WHEN)
    client.app.dependency_overrides[active_plan] = lambda: pro
    fakes.alpha.answers.extend([CONSENTED, CHAT_ROW])
    response = client.post(URL, json={"question": "Q?"})
    assert (response.status_code, response.json()["code"]) == (503, "board_unavailable")
    assert not any(c.sql.startswith("MERGE") for c in fakes.alpha.calls)


@pytest.mark.parametrize("limit", [-1, 1000.01, "0.001", "lots"])
def test_bad_daily_limit_setting_stops_startup(limit):
    with pytest.raises(ValueError):
        Settings(_env_file=None, daily_spend_limit_usd=limit)


def test_consent_and_sign_in_required(client, fakes):
    fakes.alpha.answers.append(None)
    assert client.post(URL, json={"question": "Q?"}).status_code == 403
    anonymous = TestClient(client.app)
    assert anonymous.post(URL, json={"question": "Q?"}).status_code == 401


# --- Pro after its premium sessions: standard models (docs/ANSWERS.md, row 143) --------------

HAIKU = "in.anthropic.claude-haiku-4-5-20251001-v1:0"
# Pro yearly in its second month: last month's row decides the carry-over.
PRO_YEARLY = ActivePlan(plan=get_plan("pro_yearly"), started_at=datetime(2026, 11, 1, tzinfo=UTC))
NOTHING_SPENT = {"cost_usd": Decimal(0)}


def _pro_client(fakes, limit_usd=5) -> TestClient:
    app = create_app(Settings(_env_file=None, app_env="production",
                              daily_spend_limit_usd=limit_usd))
    dbs = Databases({"alpha": fakes.alpha, "sessions": fakes.sessions_db})
    app.dependency_overrides[get_databases] = lambda: dbs
    app.dependency_overrides[get_counters] = lambda: fakes.counters
    app.dependency_overrides[get_llm] = lambda: fakes.llm
    app.dependency_overrides[get_redactor] = lambda: FakeRedactor()
    app.dependency_overrides[active_plan] = lambda: PRO_YEARLY
    return TestClient(app, headers=auth_header())


def test_pro_with_its_sessions_used_runs_the_board_on_standard_models(fakes):
    fakes.alpha.answers.extend([
        CONSENTED, CHAT_ROW,
        NOTHING_SPENT,  # the premium models' spending check
        [{"which": "current", "used": 65, "carried_in": 15}],  # this month: 50 + 15 used
        0,  # the MERGE took nothing: the month's sessions are used
        NOTHING_SPENT,  # the standard models' spending check
        BUSINESS_ROW,
    ])
    fakes.sessions_db.answers.extend([
        [], [], 1, {"message_id": "1" * 32, "seq": 1, "role": "founder", "content": "x",
                    "created_at": WHEN},
        1, {"message_id": "2" * 32, "seq": 2, "role": "board", "content": "x",
            "created_at": WHEN},
    ])
    fakes.llm.answers.append(
        json.dumps({"executives": [], "clarifying_question": "Which city do you sell in?"})
    )

    response = _pro_client(fakes).post(URL, json={"question": "How do I price my chai?"})

    assert response.status_code == 200
    assert '"models": "standard"' in response.text  # the page tells the founder
    assert [call.model for call in fakes.llm.calls] == [HAIKU]
    # Fair use counted it; nothing was taken from (or given back to) the used-up allowance.
    assert not any(c.sql.startswith("UPDATE allowance_usage") for c in fakes.alpha.calls)


def test_pro_standard_session_over_the_spending_limit_is_503_and_gives_fair_use_back(fakes):
    fakes.alpha.answers.extend([
        CONSENTED, CHAT_ROW, NOTHING_SPENT, [], 0,
        {"cost_usd": Decimal("5.00")},  # the limit was reached between the two checks
    ])
    response = _pro_client(fakes).post(URL, json={"question": "How do I price my chai?"})
    assert (response.status_code, response.json()["code"]) == (503, "board_unavailable")
    assert fakes.llm.calls == []
    assert all(value == 0 for value in fakes.counters.values.values())  # fair use given back


def test_pro_with_sessions_left_stays_on_premium_models(fakes):
    fakes.alpha.answers.extend([
        CONSENTED, CHAT_ROW, NOTHING_SPENT, [], 1, BUSINESS_ROW,
    ])
    fakes.sessions_db.answers.extend([
        [], [], 1, {"message_id": "1" * 32, "seq": 1, "role": "founder", "content": "x",
                    "created_at": WHEN},
        1, {"message_id": "2" * 32, "seq": 2, "role": "board", "content": "x",
            "created_at": WHEN},
    ])
    fakes.llm.answers.append(json.dumps({"executives": [], "clarifying_question": "Where?"}))
    response = _pro_client(fakes).post(URL, json={"question": "How do I price my chai?"})
    assert response.status_code == 200
    assert '"models": "standard"' not in response.text
    assert [call.model for call in fakes.llm.calls] == ["in.anthropic.claude-opus-5"]
