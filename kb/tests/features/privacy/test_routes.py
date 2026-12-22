"""The privacy endpoints over HTTP: signed only, strict input, delete must be confirmed."""

import json

import pytest
from fastapi.testclient import TestClient

from app.adapters.fake.database import FakeDatabase
from app.core.config import Settings
from app.main import create_app
from tests.conftest import signed_headers


def post(client: TestClient, path: str, body: dict) -> object:
    raw = json.dumps(body).encode()
    headers = {**signed_headers("POST", path, raw), "Content-Type": "application/json"}
    return client.post(path, content=raw, headers=headers)


@pytest.fixture
def ready(settings: Settings):
    app = create_app(settings, open_db=False)
    db = FakeDatabase()
    app.state.databases.writer = db
    with TestClient(app) as test_client:
        yield test_client, db


@pytest.mark.parametrize("path", ["/privacy/hide", "/privacy/restore", "/privacy/delete"])
def test_unsigned_calls_are_refused(ready, path: str) -> None:
    client, db = ready
    body = {"business_id": "biz1", "confirm": "delete permanently"}
    assert client.post(path, json=body).status_code == 401
    assert db.calls == []


def test_hide_and_restore_answer_with_counts(ready) -> None:
    client, db = ready
    db.answers.extend([{"passages": 3}, [3, 1]])
    response = post(client, "/privacy/hide", {"business_id": "biz1"})
    assert response.status_code == 200
    assert response.json() == {"business_id": "biz1", "action": "hide", "passages": 3,
                               "feedback": 0}
    assert post(client, "/privacy/restore", {"business_id": "biz1"}).status_code == 200


def test_delete_works_only_when_confirmed(ready) -> None:
    client, db = ready
    assert post(client, "/privacy/delete", {"business_id": "biz1"}).status_code == 422
    assert post(client, "/privacy/delete",
                {"business_id": "biz1", "confirm": "yes"}).status_code == 422
    assert db.calls == []
    response = post(client, "/privacy/delete",
                    {"business_id": "biz1", "confirm": "delete permanently"})
    assert response.status_code == 200 and response.json()["action"] == "delete"


@pytest.mark.parametrize("body", [
    {}, {"business_id": ""}, {"business_id": "bad id!"}, {"business_id": "x" * 37},
    {"business_id": "biz1", "surprise": 1},
])
def test_bad_input_is_rejected_without_touching_the_database(ready, body: dict) -> None:
    client, db = ready
    assert post(client, "/privacy/hide", body).status_code == 422
    assert db.calls == []


def test_without_the_write_database_the_answer_is_503(settings: Settings) -> None:
    with TestClient(create_app(settings, open_db=False)) as client:
        assert post(client, "/privacy/hide", {"business_id": "biz1"}).status_code == 503
