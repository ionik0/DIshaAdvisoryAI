"""Security middleware: body limits, headers, request IDs, safe errors, no text in logs."""

import json
import logging

import pytest
from fastapi import APIRouter, Depends
from fastapi.testclient import TestClient

from app.core.auth import verify_signature
from app.core.config import Settings
from app.core.logging import configure_logging
from app.core.models import InputModel
from app.main import create_app
from tests.conftest import signed_headers


class Question(InputModel):
    query: str


def _app_with_echo(settings: Settings) -> TestClient:
    """The app plus one signed POST route that takes a strict body, as later features will."""
    app = create_app(settings, open_db=False)
    router = APIRouter(dependencies=[Depends(verify_signature)])

    @router.post("/echo-length")
    async def echo_length(body: Question) -> dict[str, int]:
        return {"length": len(body.query)}

    @router.get("/boom")
    async def boom() -> None:
        raise RuntimeError("internal detail /secret/path")

    app.include_router(router)
    return TestClient(app, raise_server_exceptions=False)


def _post(client: TestClient, payload: dict) -> object:
    body = json.dumps(payload).encode()
    headers = {"Content-Type": "application/json", **signed_headers("POST", "/echo-length", body)}
    return client.post("/echo-length", content=body, headers=headers)


def test_security_headers_and_request_id(client: TestClient) -> None:
    response = client.get("/health")
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["Content-Security-Policy"].startswith("default-src 'none'")
    assert len(response.headers["X-Request-ID"]) == 32


def test_only_signed_requests_with_one_valid_trace_id_join_the_trace(client, capsys):
    configure_logging("INFO", json_lines=True)
    root = "ab" * 16
    signed = signed_headers("GET", "/ping")
    ok = client.get("/ping", headers={**signed, "X-Disha-Trace-ID": root})
    denied = client.get("/ping", headers={"X-Disha-Trace-ID": root})
    health = client.get("/health", headers={"X-Disha-Trace-ID": root})
    invalid = client.get("/ping", headers={
        **signed_headers("GET", "/ping"), "X-Disha-Trace-ID": "not-a-trace",
    })
    duplicate = client.get("/ping", headers=[
        *signed_headers("GET", "/ping").items(),
        ("X-Disha-Trace-ID", root), ("X-Disha-Trace-ID", root),
    ])
    assert [res.status_code for res in (ok, denied, health, invalid, duplicate)] == [200, 401, 200, 200, 200]
    logs = [json.loads(line) for line in capsys.readouterr().err.splitlines() if line.startswith("{")]
    requests = {log["request_id"]: log for log in logs if log["msg"] == "request"}
    assert requests[ok.headers["X-Request-ID"]]["trace_id"] == root
    assert ok.headers["X-Request-ID"] != root  # Keep a unique local ID for each KB call.
    for response in (denied, health, invalid, duplicate):
        assert "trace_id" not in requests[response.headers["X-Request-ID"]]


def test_unknown_field_is_rejected(settings: Settings) -> None:
    response = _post(_app_with_echo(settings), {"query": "hi", "extra": 1})
    assert response.status_code == 422


def test_422_does_not_echo_input(settings: Settings) -> None:
    response = _post(_app_with_echo(settings), {"query": 12345678})
    assert response.status_code == 422
    assert "12345678" not in response.text


def test_body_too_large_is_rejected(settings: Settings) -> None:
    small = settings.model_copy(update={"max_body_bytes": 50})
    response = _post(_app_with_echo(small), {"query": "x" * 100})
    assert response.status_code == 413


def test_unexpected_error_leaks_nothing(settings: Settings) -> None:
    client = _app_with_echo(settings)
    response = client.get("/boom", headers=signed_headers("GET", "/boom"))
    assert response.status_code == 500
    assert "secret" not in response.text
    assert set(response.json()) == {"detail", "request_id"}


def test_question_text_never_reaches_logs(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    debug = settings.model_copy(update={"log_level": "DEBUG"})
    _post(_app_with_echo(debug), {"query": "my private revenue question"})
    logs = capsys.readouterr().err  # the app logs to stderr
    assert "path=/echo-length" in logs
    assert "private revenue" not in logs


def test_outgoing_urls_with_keys_never_reach_the_logs() -> None:
    configure_logging("INFO", json_lines=True)
    assert logging.getLogger("httpx").getEffectiveLevel() >= logging.WARNING
    assert logging.getLogger("httpcore").getEffectiveLevel() >= logging.WARNING
    assert logging.getLogger("httpx2").getEffectiveLevel() >= logging.WARNING
    assert logging.getLogger("presidio-analyzer").getEffectiveLevel() >= logging.ERROR
    assert logging.getLogger("RapidOCR").getEffectiveLevel() >= logging.ERROR
