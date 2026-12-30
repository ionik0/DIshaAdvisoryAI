"""GET /ready: signed, and 200 only when models and database both work."""

from fastapi.testclient import TestClient

from app.adapters.fake.database import FakeDatabase
from app.adapters.fake.embedder import FakeEmbedder
from app.adapters.fake.reranker import FakeReranker
from app.core.db import Databases
from app.core.engines import Engines
from app.main import create_app
from tests.conftest import signed_headers

ENGINES = Engines(FakeEmbedder(), FakeReranker())


def ready(settings, engines: Engines | None, answer: dict | None, signed: bool = True) -> int:
    api = create_app(settings, open_db=False, engines=engines)
    db = FakeDatabase()
    db.answers.append(answer)
    api.state.databases = Databases(reader=db)
    with TestClient(api) as client:
        headers = signed_headers("GET", "/ready") if signed else {}
        return client.get("/ready", headers=headers).status_code


def test_ready_needs_models_and_a_database_answer(settings) -> None:
    assert ready(settings, ENGINES, {"ok": 1}) == 200
    assert ready(settings, None, {"ok": 1}) == 503
    assert ready(settings, ENGINES, None) == 503


def test_ready_is_not_public(settings) -> None:
    assert ready(settings, ENGINES, {"ok": 1}, signed=False) == 401


def test_no_database_is_not_ready(client) -> None:
    client.app.state.engines = ENGINES
    assert client.get("/ready", headers=signed_headers("GET", "/ready")).status_code == 503
