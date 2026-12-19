"""POST /embed: signing, input limits and the response shape, with the fake embedder."""

import json

import pytest
from fastapi.testclient import TestClient

from app.adapters.fake.embedder import FakeEmbedder
from app.adapters.fake.reranker import FakeReranker
from app.core.config import Settings
from app.core.engines import Engines
from app.main import create_app
from tests.conftest import signed_headers

BODY = {"texts": ["how do I price my product?"], "purpose": "query"}


def post(client: TestClient, body: dict) -> object:
    raw = json.dumps(body).encode()
    headers = {**signed_headers("POST", "/embed", raw), "Content-Type": "application/json"}
    return client.post("/embed", content=raw, headers=headers)


@pytest.fixture
def ready(settings: Settings):
    app = create_app(settings, open_db=False, engines=Engines(FakeEmbedder(), FakeReranker()))
    with TestClient(app) as test_client:
        yield test_client


def test_returns_one_unit_vector_per_text(ready: TestClient) -> None:
    response = post(ready, {**BODY, "texts": ["a", "b"]})
    assert response.status_code == 200
    data = response.json()
    assert data["dims"] == 1024
    assert len(data["vectors"]) == 2
    assert abs(sum(x * x for x in data["vectors"][0]) - 1) < 1e-6


def test_unsigned_request_is_refused(ready: TestClient) -> None:
    assert ready.post("/embed", json=BODY).status_code == 401


def test_without_models_the_answer_is_503(client: TestClient) -> None:
    assert post(client, BODY).status_code == 503


@pytest.mark.parametrize("change", [
    {"texts": []}, {"texts": ["x"] * 17}, {"texts": ["x" * 4001]}, {"texts": ["   "]},
    {"purpose": "training"}, {"extra": True},
])
def test_bad_input_is_rejected(ready: TestClient, change: dict) -> None:
    assert post(ready, {**BODY, **change}).status_code == 422
