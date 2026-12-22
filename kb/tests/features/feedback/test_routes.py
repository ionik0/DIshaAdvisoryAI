"""The feedback endpoints over HTTP: signed only, strict input, 404 for passages the business
can't see, and a note only with the personal-detail remover loaded."""

import json

import pytest
from fastapi.testclient import TestClient

from app.adapters.fake.database import FakeDatabase
from app.adapters.fake.documents import FakeReader, FakeRedactor
from app.adapters.fake.embedder import FakeEmbedder
from app.adapters.fake.reranker import FakeReranker
from app.core.config import Settings
from app.core.engines import Engines
from app.main import create_app
from tests.conftest import signed_headers

PASSAGE = "0b6f4c1e-7d2a-4f3b-9c8d-1a2b3c4d5e6f"
BODY = {"business_id": "biz1", "chunk_ids": [PASSAGE], "verdict": "helpful"}


def post(client: TestClient, body: dict) -> object:
    raw = json.dumps(body).encode()
    headers = {**signed_headers("POST", "/feedback", raw), "Content-Type": "application/json"}
    return client.post("/feedback", content=raw, headers=headers)


def make(settings: Settings, engines: Engines | None):
    app = create_app(settings, open_db=False, engines=engines)
    db = FakeDatabase()
    app.state.databases.reader = db
    app.state.databases.writer = db
    return app, db


@pytest.fixture
def ready(settings: Settings):
    engines = Engines(FakeEmbedder(), FakeReranker(), FakeRedactor(), FakeReader())
    app, db = make(settings, engines)
    with TestClient(app) as test_client:
        yield test_client, db


def test_unsigned_calls_are_refused(ready) -> None:
    client, db = ready
    assert client.post("/feedback", json=BODY).status_code == 401
    assert client.get("/feedback/summary").status_code == 401
    assert db.calls == []


@pytest.mark.parametrize("change", [
    {"verdict": "meh"}, {"chunk_ids": []}, {"chunk_ids": ["not-a-uuid"]},
    {"chunk_ids": [PASSAGE, PASSAGE]}, {"chunk_ids": [PASSAGE] * 11},
    {"note": "x" * 501}, {"note": "   "}, {"business_id": "bad id!"}, {"surprise": 1},
])
def test_bad_input_touches_nothing(ready, change: dict) -> None:
    client, db = ready
    assert post(client, {**BODY, **change}).status_code == 422
    assert db.calls == []


def test_a_click_is_saved(ready) -> None:
    client, db = ready
    db.answers.append([{"chunk_id": PASSAGE, "owner": None, "previous": None}])
    response = post(client, BODY)
    assert response.status_code == 200
    assert response.json() == {"saved": 1}


def test_a_passage_the_business_cant_see_is_404_and_not_echoed(ready) -> None:
    client, db = ready
    response = post(client, BODY)  # the lookup finds nothing
    assert response.status_code == 404
    assert PASSAGE not in response.text
    assert "kb_feedback" not in db.saved


def test_a_note_needs_the_remover(settings: Settings) -> None:
    app, db = make(settings, Engines(FakeEmbedder(), FakeReranker()))  # no remover loaded
    with TestClient(app) as client:
        assert post(client, {**BODY, "note": "old rate"}).status_code == 503
        db.answers.append([{"chunk_id": PASSAGE, "owner": None, "previous": None}])
        assert post(client, BODY).status_code == 200  # without a note it still works
    assert db.saved["kb_feedback"][0]["note"] is None


def test_the_summary_answers_with_counts(ready) -> None:
    client, db = ready
    db.answers.append([{"chunk_id": PASSAGE, "source_id": "disha-playbooks", "title": "GST",
                        "helpful": 1, "wrong": 3, "updated_at": "2026-12-20T10:00:00"}])
    response = client.get("/feedback/summary", headers=signed_headers("GET", "/feedback/summary"))
    assert response.status_code == 200
    [row] = response.json()["passages"]
    assert (row["title"], row["helpful"], row["wrong"]) == ("GST", 1, 3)
    assert set(row) == {"chunk_id", "source_id", "title", "helpful", "wrong", "updated_at"}
