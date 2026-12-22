"""POST /retrieve over HTTP: signing, input limits, 503s and a full signed call."""

import json

import pytest
from fastapi.testclient import TestClient

from app.adapters.fake.database import FakeDatabase
from app.adapters.fake.embedder import FakeEmbedder
from app.adapters.fake.reranker import FakeReranker
from app.core.config import Settings
from app.core.engines import Engines
from app.main import create_app
from tests.conftest import signed_headers
from tests.features.retrieval.rows import chunk

BODY = {"query": "how to price a saas product", "agent_role": "cfo", "business_id": "biz1"}


def post(client: TestClient, body: dict) -> object:
    raw = json.dumps(body).encode()
    headers = {**signed_headers("POST", "/retrieve", raw), "Content-Type": "application/json"}
    return client.post("/retrieve", content=raw, headers=headers)


@pytest.fixture
def ready(settings: Settings):
    app = create_app(settings, open_db=False, engines=Engines(FakeEmbedder(), FakeReranker()))
    db = FakeDatabase()
    app.state.databases.reader = db
    with TestClient(app) as test_client:
        yield test_client, db


def test_unsigned_request_is_refused(ready) -> None:
    client, _ = ready
    assert client.post("/retrieve", json=BODY).status_code == 401


def test_without_database_or_models_the_answer_is_503(client: TestClient) -> None:
    response = post(client, BODY)
    assert response.status_code == 503
    assert response.json()["detail"] == "Service temporarily unavailable."


@pytest.mark.parametrize("change", [
    {"query": "x" * 2001}, {"query": "   "}, {"top_k": 6}, {"top_k": 0},
    {"agent_role": "cto"}, {"business_id": "bad id!"}, {"surprise": 1},
    {"profile": {"country": "XX"}}, {"profile": {"plan": "gold"}},
    {"profile": {"industry": "crypto"}}, {"profile": {"team_size": 0}},
])
def test_bad_input_is_rejected(ready, change: dict) -> None:
    client, _ = ready
    assert post(client, {**BODY, **change}).status_code == 422


def test_unknown_city_is_dropped_not_rejected(ready) -> None:
    client, _ = ready
    assert post(client, {**BODY, "profile": {"city": "Atlantis"}}).status_code == 200


def test_signed_call_returns_cited_passages(ready) -> None:
    client, db = ready
    db.answers.extend([[chunk("a", "price your saas product on value")], []])
    response = post(client, BODY)
    assert response.status_code == 200
    data = response.json()
    assert data["found"] is True
    assert data["request_id"] == response.headers["X-Request-ID"]
    assert data["passages"][0]["label"] == "[Disha Method: Disha Advisory, Dec 2026]"


def test_agent_role_must_be_sent_but_may_be_null(ready) -> None:
    client, _ = ready
    assert post(client, {**BODY, "agent_role": None}).status_code == 200
    body = {k: v for k, v in BODY.items() if k != "agent_role"}
    assert post(client, body).status_code == 422
