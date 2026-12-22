"""POST /documents over HTTP: signing, limits, errors that leak nothing."""

import base64
import json

import pytest
from fastapi.testclient import TestClient

from app.adapters.fake.database import FakeDatabase
from app.adapters.fake.documents import FakeReader, FakeRedactor
from app.adapters.fake.embedder import FakeEmbedder
from app.adapters.fake.reranker import FakeReranker
from app.core.config import Settings
from app.core.engines import Engines
from app.core.security import UPLOAD_BODY_BYTES
from app.main import create_app
from tests.conftest import signed_headers

DOC = "0b6f4c1e-7d2a-4f3b-9c8d-1a2b3c4d5e6f"
BODY = {"business_id": "biz1", "document_id": DOC, "file_name": "plan.txt", "kind": "txt",
        "content": base64.b64encode(b"We sell seeds to farmers in Pune.").decode()}


def post(client: TestClient, body: dict) -> object:
    raw = json.dumps(body).encode()
    headers = {**signed_headers("POST", "/documents", raw), "Content-Type": "application/json"}
    return client.post("/documents", content=raw, headers=headers)


@pytest.fixture
def ready(settings: Settings):
    engines = Engines(FakeEmbedder(), FakeReranker(), FakeRedactor(), FakeReader())
    app = create_app(settings, open_db=False, engines=engines)
    db = FakeDatabase()
    app.state.databases.reader = db
    app.state.databases.writer = db
    with TestClient(app) as test_client:
        yield test_client, db


def test_unsigned_upload_is_refused(ready) -> None:
    client, _ = ready
    assert client.post("/documents", json=BODY).status_code == 401


def test_signed_upload_is_stored(ready) -> None:
    client, db = ready
    response = post(client, BODY)
    assert response.status_code == 200
    assert response.json()["status"] == "loaded"
    assert db.saved["kb_chunks"][0]["business_id"] == "biz1"


@pytest.mark.parametrize("change", [
    {"business_id": "bad id!"}, {"document_id": "not-a-uuid"}, {"kind": "exe"}, {"kind": "jpeg"},
    {"file_name": "x" * 201}, {"file_name": ""}, {"country": "XX"}, {"content": "%%%%"},
    {"content": "abc"}, {"content": "YWJj ZGVm"},
    {"keep_names": ["Krishi Mitra"] * 11}, {"keep_names": ["x" * 101]}, {"keep_names": [" "]},
    {"surprise": 1},
])
def test_bad_input_is_rejected(ready, change: dict) -> None:
    client, _ = ready
    assert post(client, {**BODY, **change}).status_code == 422


def test_a_file_over_10_mb_is_rejected(ready) -> None:
    client, _ = ready
    big = base64.b64encode(b"a" * (10 * 1024 * 1024 + 1)).decode()
    assert post(client, {**BODY, "content": big}).status_code == 422


def test_the_larger_body_limit_is_for_uploads_only(ready) -> None:
    client, _ = ready
    raw = b"x" * 300_000  # over the normal 256 KB limit, under the upload limit
    headers = {**signed_headers("POST", "/retrieve", raw), "Content-Type": "application/json"}
    assert client.post("/retrieve", content=raw, headers=headers).status_code == 413
    too_big = {"Content-Length": str(UPLOAD_BODY_BYTES + 1)}
    assert client.post("/documents", content=b"", headers=too_big).status_code == 413


def test_an_unreadable_file_gets_a_plain_message(ready) -> None:
    client, _ = ready
    response = post(client, {**BODY, "content": base64.b64encode(b"BAD").decode()})
    assert response.status_code == 422
    assert response.json()["detail"] == "The PDF could not be read. It may be damaged."
    assert "request_id" in response.json()


def test_a_resent_document_is_409_without_echoing_the_id(ready) -> None:
    client, db = ready
    db.answers.append({"found": 1})
    response = post(client, BODY)
    assert response.status_code == 409
    assert DOC not in response.text


def test_without_upload_engines_the_answer_is_503(settings: Settings) -> None:
    app = create_app(settings, open_db=False, engines=Engines(FakeEmbedder(), FakeReranker()))
    db = FakeDatabase()
    app.state.databases.reader = db
    app.state.databases.writer = db
    with TestClient(app) as client:
        assert post(client, BODY).status_code == 503


def test_an_empty_text_file_is_refused(ready) -> None:
    client, db = ready
    response = post(client, {**BODY, "content": base64.b64encode(b"   ").decode()})
    assert response.status_code == 422
    assert "kb_chunks" not in db.saved


# --- deleting one file -----------------------------------------------------------------------

DELETE = {"business_id": "biz1", "document_id": DOC, "confirm": "delete permanently"}


def delete(client: TestClient, body: dict) -> object:
    raw = json.dumps(body).encode()
    headers = {**signed_headers("POST", "/documents/delete", raw),
               "Content-Type": "application/json"}
    return client.post("/documents/delete", content=raw, headers=headers)


def test_unsigned_delete_is_refused(ready) -> None:
    client, db = ready
    assert client.post("/documents/delete", json=DELETE).status_code == 401
    assert db.calls == []


@pytest.mark.parametrize("change", [
    {"confirm": "yes"}, {"confirm": None}, {"document_id": "not-a-uuid"},
    {"business_id": "bad id!"}, {"surprise": 1},
])
def test_bad_delete_input_touches_nothing(ready, change: dict) -> None:
    client, db = ready
    assert delete(client, {**DELETE, **change}).status_code == 422
    assert db.calls == []


def test_delete_needs_the_confirm_field(ready) -> None:
    client, db = ready
    body = {k: v for k, v in DELETE.items() if k != "confirm"}
    assert delete(client, body).status_code == 422
    assert db.calls == []


def test_upload_delete_and_upload_again(ready) -> None:
    """The founder's flow: upload a file, remove it, upload the same file again."""
    client, db = ready
    assert post(client, BODY).json()["status"] == "loaded"
    db.answers.append({"found": 1})  # the file is stored now
    assert post(client, BODY).status_code == 409
    db.answers.extend([{"passages": 1}, [0, 1, 1]])
    response = delete(client, DELETE)
    assert response.status_code == 200
    assert response.json() == {"document_id": DOC, "passages": 1, "feedback": 0}
    assert post(client, BODY).json()["status"] == "loaded"  # stored again
