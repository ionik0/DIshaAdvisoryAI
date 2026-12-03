"""The development-only endpoint POST /api/dev/agents/{role}."""

import json
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from app.adapters.fake.database import FakeDatabase
from app.adapters.fake.llm import FakeLLM
from app.adapters.fake.redactor import FakeRedactor
from app.core.config import Settings
from app.core.db import Databases, get_databases
from app.features.agents.service import get_llm, get_redactor
from app.features.consent.config import CONSENT_VERSION
from app.main import create_app
from tests.clerk_test_keys import auth_header

WHEN = datetime(2026, 12, 1, 9, 30, tzinfo=UTC)
CONSENTED = {"version": CONSENT_VERSION, "anonymised_use": False, "created_at": WHEN}
ANSWER = json.dumps(
    {"summary": "Fine.", "points": [], "risks": [], "calculations": [],
     "questions_for_founder": [], "confidence": "low"}
)


@pytest.fixture
def llm() -> FakeLLM:
    return FakeLLM()


@pytest.fixture
def dev_app(llm):
    app = create_app(Settings(_env_file=None, app_env="development"))
    alpha = FakeDatabase()
    alpha.answers.append(CONSENTED)
    app.dependency_overrides[get_databases] = lambda: Databases({"alpha": alpha})
    app.dependency_overrides[get_llm] = lambda: llm
    app.dependency_overrides[get_redactor] = lambda: FakeRedactor({"Asha": "<PERSON>"})
    return app


def test_try_an_agent_in_development(dev_app, llm):
    llm.answers.append(ANSWER)
    response = TestClient(dev_app, headers=auth_header()).post(
        "/api/dev/agents/cmo", json={"question": "I am Asha. How do I price chai?"}
    )
    assert response.status_code == 200
    assert response.json()["finding"]["summary"] == "Fine."
    assert "Asha" not in llm.calls[0].user  # redacted before the model saw it


def test_agent_not_on_the_plan_is_403(dev_app, llm):
    response = TestClient(dev_app, headers=auth_header()).post(
        "/api/dev/agents/cfo", json={"question": "Runway?"}
    )
    assert (response.status_code, response.json()["code"]) == (403, "not_in_plan")
    assert llm.calls == []


def test_wrong_shape_answer_is_502(dev_app, llm):
    llm.answers.append("not json")
    response = TestClient(dev_app, headers=auth_header()).post(
        "/api/dev/agents/cmo", json={"question": "Q?"}
    )
    assert (response.status_code, response.json()["code"]) == (502, "agent_output_invalid")


@pytest.mark.parametrize(
    "body", [{"question": ""}, {"question": "x" * 2001}, {"question": "ok", "user_id": "u"}]
)
def test_bad_input_is_422(dev_app, body):
    response = TestClient(dev_app, headers=auth_header()).post("/api/dev/agents/cmo", json=body)
    assert response.status_code == 422


def test_unknown_role_is_422(dev_app):
    response = TestClient(dev_app, headers=auth_header()).post(
        "/api/dev/agents/arguer", json={"question": "Q?"}
    )
    assert response.status_code == 422


def test_no_model_api_set_up_is_503():
    app = create_app(Settings(_env_file=None, app_env="development", groq_api_key=""))
    alpha = FakeDatabase()
    alpha.answers.append(CONSENTED)
    app.dependency_overrides[get_databases] = lambda: Databases({"alpha": alpha})
    app.dependency_overrides[get_redactor] = lambda: FakeRedactor()
    with TestClient(app, headers=auth_header()) as client:  # runs startup: no key, no client
        response = client.post("/api/dev/agents/cmo", json={"question": "Q?"})
    assert response.status_code == 503


def test_real_wiring_uses_the_app_model_and_redactor():
    # No llm/redactor overrides: the app's own state is used; startup and shutdown run.
    app = create_app(Settings(_env_file=None, app_env="development"))
    alpha = FakeDatabase()
    alpha.answers.append(CONSENTED)
    app.dependency_overrides[get_databases] = lambda: Databases({"alpha": alpha})
    llm = FakeLLM()
    llm.answers.append(ANSWER)
    with TestClient(app, headers=auth_header()) as client:
        app.state.llm = llm  # replaces the Groq client opened at startup
        app.state.redactor = FakeRedactor()
        response = client.post("/api/dev/agents/cmo", json={"question": "Q?"})
    assert response.status_code == 200
    assert llm.closed  # shutdown closed the model client


def test_not_there_in_production():
    app = create_app(Settings(_env_file=None, app_env="production"))
    response = TestClient(app, headers=auth_header()).post(
        "/api/dev/agents/cmo", json={"question": "Q?"}
    )
    assert response.status_code == 404
