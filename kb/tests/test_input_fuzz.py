"""Thousands of odd inputs at every signed endpoint (hypothesis; Slice 6c, ANSWERS 109).

Each endpoint gets its valid body changed in random ways (a field replaced by any JSON value,
a field removed, an unknown field added) and also completely random bodies. Whatever comes in,
the KB must answer with a known status, never a 500 or a stack trace, always with a request
ID, and a refused request (422) must not have touched the database. Fakes only (Rule 0).
"""

import base64
import json

import pytest
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from app.adapters.fake.answer import FakeAnswerModel
from app.adapters.fake.database import FakeDatabase
from app.adapters.fake.documents import FakeReader, FakeRedactor
from app.adapters.fake.embedder import FakeEmbedder
from app.adapters.fake.reranker import FakeReranker
from app.core.config import Settings
from app.core.engines import Engines
from app.main import create_app
from tests.conftest import TEST_KEY, signed_headers

ID = "0b6f4c1e-7d2a-4f3b-9c8d-1a2b3c4d5e6f"
VALID = {
    "/retrieve": {"query": "how to price a saas product", "agent_role": "cfo",
                  "business_id": "biz1"},
    "/ask": {"query": "how to price a saas product", "business_id": "biz1"},
    "/embed": {"texts": ["how do I price my product?"], "purpose": "query"},
    "/documents": {"business_id": "biz1", "document_id": ID, "file_name": "plan.txt",
                   "kind": "txt", "content": base64.b64encode(b"We sell seeds.").decode()},
    "/documents/delete": {"business_id": "biz1", "document_id": ID,
                          "confirm": "delete permanently"},
    "/privacy/hide": {"business_id": "biz1"},
    "/privacy/restore": {"business_id": "biz1"},
    "/privacy/delete": {"business_id": "biz1", "confirm": "delete permanently"},
    "/feedback": {"business_id": "biz1", "chunk_ids": [ID], "verdict": "wrong"},
}
# 200 done, 400 body not readable, 404 not found, 409 already stored, 413 too big,
# 422 refused, 429 daily cap used,
# 503 a model or database not available. Anything else (above all 500) is a bug.
KNOWN = {200, 400, 404, 409, 413, 422, 429, 503}

JSON = st.recursive(
    st.none() | st.booleans() | st.integers() | st.floats(allow_nan=False)
    | st.text(max_size=50),
    lambda inner: st.lists(inner, max_size=4) | st.dictionaries(st.text(max_size=8), inner,
                                                                 max_size=4),
    max_leaves=10,
)


@st.composite
def changed(draw, path: str) -> object:
    """The valid body with one random change, or a completely random body."""
    body = dict(VALID[path])
    how = draw(st.sampled_from(["replace", "remove", "add", "random"]))
    if how == "random":
        return draw(JSON)
    key = draw(st.sampled_from(sorted(body)))
    if how == "replace":
        body[key] = draw(JSON)
    elif how == "remove":
        del body[key]
    else:
        body[draw(st.text(min_size=1, max_size=12))] = draw(JSON)
    return body


@pytest.fixture(scope="module")
def ready():
    config = Settings(_env_file=None, app_env="development", kb_api_key=TEST_KEY)
    engines = Engines(FakeEmbedder(), FakeReranker(), FakeRedactor(), FakeReader())
    app = create_app(config, open_db=False, engines=engines,
                     # replies the answer check refuses: /ask then gives its fixed reply
                     answer_model=FakeAnswerModel(["not json"] * 2000))
    db = FakeDatabase()
    app.state.databases.reader = db
    app.state.databases.writer = db
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client, db


def send(client: TestClient, path: str, body: object):
    raw = json.dumps(body).encode()
    headers = {**signed_headers("POST", path, raw), "Content-Type": "application/json"}
    return client.post(path, content=raw, headers=headers)


def check(response, db: FakeDatabase, writes_before: int) -> None:
    assert response.status_code in KNOWN, response.text
    assert response.headers.get("X-Request-ID")
    assert "Traceback" not in response.text and 'File "' not in response.text
    response.json()  # always JSON
    if response.status_code == 422:
        writes = [c for c in db.calls if c.method.startswith("execute")]
        assert len(writes) == writes_before  # a refused request changed nothing


@pytest.mark.parametrize("path", sorted(VALID))
def test_odd_bodies_never_break_an_endpoint(ready, path: str) -> None:
    client, db = ready

    @settings(max_examples=150, deadline=None,
              suppress_health_check=[HealthCheck.function_scoped_fixture])
    @given(body=changed(path))
    def run(body: object) -> None:
        db.answers.clear()  # each example starts with nothing queued
        before = len([c for c in db.calls if c.method.startswith("execute")])
        check(send(client, path, body), db, before)

    run()


@given(raw=st.binary(max_size=200))
@settings(max_examples=150, deadline=None,
          suppress_health_check=[HealthCheck.function_scoped_fixture])
def test_bytes_that_are_not_json_are_refused_cleanly(ready, raw: bytes) -> None:
    client, db = ready
    headers = {**signed_headers("POST", "/feedback", raw), "Content-Type": "application/json"}
    response = client.post("/feedback", content=raw, headers=headers)
    assert response.status_code in {400, 422}, response.text
    assert response.json()["request_id"] == response.headers["X-Request-ID"]
    assert "feedback" not in db.saved
