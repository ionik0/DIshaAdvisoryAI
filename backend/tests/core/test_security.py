"""Security baseline: headers, body limits, request IDs, clean errors, docs, CORS, private logs."""

import logging
from typing import Annotated

import pytest
from fastapi import Depends
from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app import main
from app.adapters.fake.counters import FakeCounters
from app.adapters.fake.database import FakeDatabase
from app.core.config import Settings
from app.core.db import Databases, get_databases
from app.core.logging import request_trace
from app.core.security import SecurityMiddleware
from app.main import create_app
from tests.clerk_test_keys import auth_header


def _client(**settings) -> TestClient:
    app = create_app(Settings(_env_file=None, **settings))
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def prod() -> TestClient:
    return _client(app_env="production")


# --- security headers and request IDs -------------------------------------------------------


def test_security_headers_on_every_response(prod):
    responses = (prod.get("/api/health"), prod.get("/api/no-such-page"), prod.get("/api/plans"))
    for response in responses:  # 200, 404 and 401
        headers = response.headers
        assert headers["x-content-type-options"] == "nosniff"
        assert headers["x-frame-options"] == "DENY"
        assert headers["referrer-policy"] == "no-referrer"
        assert headers["cache-control"] == "no-store"
        assert headers["content-security-policy"] == "default-src 'none'; frame-ancestors 'none'"
        assert headers["strict-transport-security"].startswith("max-age=")


def test_no_hsts_in_development():
    response = _client(app_env="development").get("/api/health")
    assert "strict-transport-security" not in response.headers


def test_each_request_gets_its_own_id(prod):
    first = prod.get("/api/health").headers["x-request-id"]
    second = prod.get("/api/health").headers["x-request-id"]
    assert len(first) == 32 and first != second


def test_stream_inherits_server_trace_and_ignores_inbound_trace(prod):
    async def stream():
        yield request_trace.get()

    @prod.app.get("/test-trace")
    async def test_trace():
        return StreamingResponse(stream())

    supplied = "a" * 32
    first = prod.get("/test-trace", headers={"X-Disha-Trace-ID": supplied})
    second = prod.get("/test-trace")
    assert first.text == first.headers["x-request-id"] != supplied
    assert second.text == second.headers["x-request-id"] != first.text


# --- body limits ----------------------------------------------------------------------------


def test_body_too_large_is_413():
    client = _client(app_env="production", max_body_bytes=100)
    response = client.post(
        "/api/calculators/cac", content=b"x" * 200, headers={"content-type": "application/json"}
    )
    assert response.status_code == 413
    assert response.json()["detail"] == "Request body is too large."
    assert response.headers["x-content-type-options"] == "nosniff"


def test_invalid_content_length_is_400():
    # Servers normally reject this before it reaches the app; the middleware checks again.
    middleware = SecurityMiddleware(app=None, max_body_bytes=100, production=True)
    scope = {"method": "POST", "headers": [(b"content-length", b"abc")]}
    assert middleware._body_problem(scope) == (400, "Invalid Content-Length header.")


UPLOAD = "/api/businesses/" + "b" * 32 + "/documents"


def _scope(method: str, path: str, length: int) -> dict:
    return {"method": method, "path": path, "headers": [(b"content-length", str(length).encode())]}


def test_a_file_upload_may_be_larger_than_other_bodies():
    # A 10 MB file in base64 is about 14 MB; every other body keeps the small limit.
    middleware = SecurityMiddleware(app=None, max_body_bytes=1_000_000, production=True)
    assert middleware._body_problem(_scope("POST", UPLOAD, 14_000_000)) is None
    too_large = (413, "Request body is too large.")
    assert middleware._body_problem(_scope("POST", UPLOAD, 14_200_001)) == too_large


@pytest.mark.parametrize(("method", "path"), [
    ("POST", "/api/calculators/cac"),
    ("POST", UPLOAD + "/" + "1" * 36 + "/delete"),  # removing a file is a small request
    ("POST", UPLOAD.upper()),
    ("POST", "/api/businesses/" + "b" * 31 + "/documents"),
    ("PUT", UPLOAD),
])
def test_only_the_upload_endpoint_gets_the_larger_limit(method, path):
    middleware = SecurityMiddleware(app=None, max_body_bytes=1_000_000, production=True)
    assert middleware._body_problem(_scope(method, path, 2_000_000)) == \
        (413, "Request body is too large.")


def test_startup_and_shutdown_pass_through():
    app = create_app(Settings(_env_file=None, app_env="production"))
    with TestClient(app) as client:  # "with" runs the app's startup and shutdown
        assert client.get("/api/health").status_code == 200


def test_body_without_length_is_411(prod):
    # A streamed body is sent without Content-Length, so its size can't be checked up front.
    json_type = {"content-type": "application/json"}
    response = prod.post("/api/calculators/cac", content=iter([b"{}"]), headers=json_type)
    assert response.status_code == 411


# --- errors leak nothing --------------------------------------------------------------------


def test_unexpected_error_is_a_clean_500():
    app = create_app(Settings(_env_file=None, app_env="production"))

    @app.get("/api/boom")
    async def boom() -> None:
        raise RuntimeError("internal detail: table USERS, file C:/secret/path.py")

    response = TestClient(app, raise_server_exceptions=False).get("/api/boom")
    assert response.status_code == 500
    body = response.json()
    assert body["detail"] == "Internal server error."
    assert body["request_id"] == response.headers["x-request-id"]
    assert "USERS" not in response.text and "secret" not in response.text
    assert response.headers["x-frame-options"] == "DENY"


def test_error_after_the_response_started_is_still_logged():
    app = create_app(Settings(_env_file=None, app_env="production"))

    async def chunks():
        yield b"partial"
        raise RuntimeError("stream broke")

    @app.get("/api/stream")
    async def stream() -> StreamingResponse:
        return StreamingResponse(chunks())

    capture = _Capture()
    logger = logging.getLogger("app.core.security")
    logger.addHandler(capture)
    try:
        response = TestClient(app, raise_server_exceptions=False).get("/api/stream")
    finally:
        logger.removeHandler(capture)

    assert response.status_code == 200  # the status was already sent before the error
    assert any(r.getMessage() == "unhandled error" for r in capture.records)


def test_database_unavailable_is_a_clean_503():
    app = create_app(Settings(_env_file=None, app_env="production"))

    @app.get("/api/needs-alpha")
    async def needs_alpha(databases: Annotated[Databases, Depends(get_databases)]) -> None:
        databases.get("alpha")  # nothing is set up in tests

    capture = _Capture()
    logger = logging.getLogger("app.core.security")
    logger.addHandler(capture)
    try:
        response = TestClient(app).get("/api/needs-alpha")
    finally:
        logger.removeHandler(capture)

    assert response.status_code == 503
    assert response.json() == {
        "detail": "Service temporarily unavailable.",
        "request_id": response.headers["x-request-id"],
    }
    assert response.headers["x-frame-options"] == "DENY"
    [warning] = [r for r in capture.records if r.getMessage() == "service unavailable"]
    assert warning.request_id == response.headers["x-request-id"]
    assert "alpha" in warning.reason


def test_startup_opens_and_shutdown_closes_the_databases(monkeypatch):
    fake = FakeDatabase()

    async def fake_open(settings):
        return Databases({"alpha": fake})

    monkeypatch.setattr(main, "open_databases", fake_open)
    app = create_app(Settings(_env_file=None, app_env="production"))
    with TestClient(app):  # "with" runs startup and shutdown
        assert app.state.databases.get("alpha") is fake
        assert not fake.closed
    assert fake.closed


def test_validation_errors_do_not_echo_input(prod):
    body = {"sales_marketing_spend_inr": "private-text-12345", "new_customers": 2}
    response = prod.post("/api/calculators/cac", json=body, headers=auth_header())
    assert response.status_code == 422
    assert "private-text-12345" not in response.text
    error = response.json()["detail"][0]
    assert set(error) == {"loc", "msg", "type"}


# --- docs only in development ---------------------------------------------------------------


def test_docs_off_in_production(prod):
    assert prod.get("/docs").status_code == 404
    assert prod.get("/openapi.json").status_code == 404


def test_docs_on_in_development():
    client = _client(app_env="development")
    response = client.get("/docs")
    assert response.status_code == 200
    assert "content-security-policy" not in response.headers  # Swagger needs its scripts
    assert client.get("/openapi.json").status_code == 200


def test_production_is_the_default():
    assert Settings(_env_file=None).is_production


@pytest.mark.parametrize(
    "bad",
    [
        {"clerk_jwt_key": ""},
        {"clerk_issuer": ""},
        {"clerk_issuer": "http://clerk.test.example"},
        {"clerk_authorized_parties": []},
        {"clerk_authorized_parties": ["http://localhost:3000"]},
    ],
)
def test_production_refuses_to_start_without_sign_in(bad):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, app_env="production", **bad)


def test_production_refuses_to_start_without_redis():
    with pytest.raises(ValidationError, match="REDIS_URL"):
        Settings(_env_file=None, app_env="production", redis_url="")


def test_bedrock_region_must_be_in_india():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, bedrock_region="us-east-1")
    assert Settings(_env_file=None, bedrock_region="ap-south-2").bedrock_region == "ap-south-2"


def test_production_with_paid_models_on_needs_a_bedrock_key():
    with pytest.raises(ValidationError, match="BEDROCK_API_KEY"):
        Settings(
            _env_file=None, app_env="production", daily_spend_limit_usd=5, bedrock_api_key=""
        )
    with_key = Settings(
        _env_file=None, app_env="production", daily_spend_limit_usd=5, bedrock_api_key="k-test"
    )
    assert with_key.daily_spend_limit_usd == 5


def test_production_with_paid_models_off_runs_without_a_bedrock_key():
    settings = Settings(
        _env_file=None, app_env="production", daily_spend_limit_usd=0, bedrock_api_key=""
    )
    assert settings.is_production


def test_shutdown_closes_redis():
    app = create_app(Settings(_env_file=None, app_env="production"))
    counters = FakeCounters()
    app.state.counters = counters
    with TestClient(app):
        pass
    assert counters.closed


def test_dev_sign_in_is_refused_in_production():
    with pytest.raises(ValidationError, match="DEV_SIGN_IN"):
        Settings(_env_file=None, app_env="production", dev_sign_in=True)


def test_dev_sign_in_is_off_by_default():
    assert Settings(_env_file=None, app_env="development").dev_sign_in is False


def test_dev_sign_in_works_only_with_the_dev_token():
    app = create_app(Settings(_env_file=None, app_env="development", dev_sign_in=True))
    client = TestClient(app)
    assert client.get("/api/plans", headers={"Authorization": "Bearer dev"}).status_code == 200
    assert client.get("/api/plans", headers={"Authorization": "Bearer other"}).status_code == 401
    assert client.get("/api/plans").status_code == 401


def test_development_may_run_without_sign_in():
    settings = Settings(_env_file=None, app_env="development", clerk_jwt_key="")
    assert not settings.is_production


def test_settings_errors_do_not_print_other_settings():
    with pytest.raises(ValidationError) as error:
        Settings(
            _env_file=None, app_env="production", cors_origins=["*"], db_alpha_password="pw-9z"
        )
    assert "pw-9z" not in str(error.value)
    assert "BEGIN PUBLIC KEY" not in str(error.value)


# --- CORS -----------------------------------------------------------------------------------


@pytest.mark.parametrize("origin", ["http://example.com", "*", "example.com"])
def test_production_refuses_unsafe_cors_origins(origin):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, app_env="production", cors_origins=[origin])


def test_cors_allows_only_listed_origins():
    client = _client(app_env="production", cors_origins=["https://app.example.com"])
    good = {"origin": "https://app.example.com", "access-control-request-method": "GET"}
    bad = {"origin": "https://evil.example", "access-control-request-method": "GET"}

    allowed = client.options("/api/plans", headers=good)
    assert allowed.headers["access-control-allow-origin"] == "https://app.example.com"

    blocked = client.options("/api/plans", headers=bad)
    assert "access-control-allow-origin" not in blocked.headers


def test_no_cors_by_default(prod):
    response = prod.get("/api/health", headers={"origin": "https://evil.example"})
    assert "access-control-allow-origin" not in response.headers


# --- request log: useful, but no personal data ----------------------------------------------


class _Capture(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)


def test_request_log_has_no_query_string_or_personal_data(prod):
    capture = _Capture()
    logger = logging.getLogger("app.core.security")
    logger.addHandler(capture)
    try:
        prod.get("/api/health?email=someone@example.com")
    finally:
        logger.removeHandler(capture)

    [record] = [r for r in capture.records if r.getMessage() == "request"]
    assert record.path == "/api/health"
    assert record.status == 200
    assert record.ms >= 0
    assert "someone@example.com" not in str(vars(record))
