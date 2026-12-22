"""POST /ask over HTTP: signing, input limits, 503 and 429, and a full signed call."""

import json

import pytest
from fastapi.testclient import TestClient

from app.adapters.fake.answer import FakeAnswerModel
from app.adapters.fake.database import FakeDatabase
from app.adapters.fake.documents import FakeRedactor
from app.adapters.fake.embedder import FakeEmbedder
from app.adapters.fake.reranker import FakeReranker
from app.core.config import Settings
from app.core.engines import Engines
from app.main import create_app
from tests.conftest import signed_headers
from tests.features.retrieval.rows import chunk

BODY = {"query": "how to price a saas product", "business_id": "biz1"}
TAG = "[Disha Method: Disha Advisory, Dec 2026]"
TEXT = "price your saas product on value"
REPLY = json.dumps({"found": True, "points": [{"text": "Price on value.", "source": TAG}]})


def post(client: TestClient, body: dict):
    raw = json.dumps(body).encode()
    headers = {**signed_headers("POST", "/ask", raw), "Content-Type": "application/json"}
    return client.post("/ask", content=raw, headers=headers)


def make(settings: Settings, model, cap: int = 5):
    settings = settings.model_copy(update={"ask_daily_cap": cap})
    engines = Engines(FakeEmbedder(), FakeReranker(), redactor=FakeRedactor())
    app = create_app(settings, open_db=False, engines=engines, answer_model=model)
    db = FakeDatabase()
    app.state.databases.reader = db
    return app, db


@pytest.fixture
def ready(settings: Settings):
    app, db = make(settings, FakeAnswerModel([REPLY] * 3))
    with TestClient(app) as test_client:
        yield test_client, db


def found(db: FakeDatabase) -> None:
    db.answers.extend([[chunk("a", TEXT)], [chunk("a", TEXT)], []])


def test_unsigned_request_is_refused(ready) -> None:
    client, _ = ready
    assert client.post("/ask", json=BODY).status_code == 401


def test_without_database_or_models_the_answer_is_503(client: TestClient) -> None:
    assert post(client, BODY).status_code == 503


def test_without_a_groq_key_the_answer_is_503(settings: Settings) -> None:
    app, db = make(settings, None)
    found(db)
    with TestClient(app) as test_client:
        response = post(test_client, BODY)
    assert response.status_code == 503
    assert response.json()["detail"] == "Service temporarily unavailable."


@pytest.mark.parametrize("change", [
    {"query": "x" * 2001}, {"query": "  "}, {"business_id": "bad id!"}, {"agent_role": "cto"},
    {"surprise": 1}, {"profile": {"plan": "pro_pack"}}, {"include_private": "maybe"},
])
def test_bad_input_is_rejected_without_a_model_call(ready, change: dict) -> None:
    client, db = ready
    assert post(client, {**BODY, **change}).status_code == 422
    assert db.calls == []


def test_a_signed_call_returns_a_checked_answer(ready) -> None:
    client, db = ready
    found(db)
    response = post(client, BODY)
    assert response.status_code == 200
    data = response.json()
    assert data["answered"] is True
    assert data["citations"][0]["label"] == TAG
    assert data["usage"]["model"] == "fake-model"
    assert data["request_id"]


def test_the_shared_daily_cap_answers_429(settings: Settings) -> None:
    app, db = make(settings, FakeAnswerModel([REPLY]), cap=1)
    found(db)
    found(db)
    with TestClient(app) as test_client:
        assert post(test_client, BODY).status_code == 200
        response = post(test_client, BODY)
    assert response.status_code == 429
    assert response.json()["detail"].startswith("Today's limit for quick answers")
