"""Request signing: every way a request can fail to prove it came from the backend."""

import time

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from tests.conftest import signed_headers


def test_signed_request_is_accepted(client: TestClient) -> None:
    response = client.get("/ping", headers=signed_headers("GET", "/ping"))
    assert response.status_code == 200


def test_missing_headers_are_refused(client: TestClient) -> None:
    response = client.get("/ping")
    assert response.status_code == 401
    assert response.json()["detail"] == "Not authorised."


def test_wrong_key_is_refused(client: TestClient) -> None:
    headers = signed_headers("GET", "/ping", key="another-key-entirely-0123456789abcdef")
    assert client.get("/ping", headers=headers).status_code == 401


def test_expired_timestamp_is_refused(client: TestClient) -> None:
    # 120 s: well past the 60 s limit, so a slow machine never makes this pass by accident.
    headers = signed_headers("GET", "/ping", at=int(time.time()) - 120)
    assert client.get("/ping", headers=headers).status_code == 401


def test_future_timestamp_is_refused(client: TestClient) -> None:
    headers = signed_headers("GET", "/ping", at=int(time.time()) + 120)
    assert client.get("/ping", headers=headers).status_code == 401


def test_signature_for_another_path_is_refused(client: TestClient) -> None:
    headers = signed_headers("GET", "/health")
    assert client.get("/ping", headers=headers).status_code == 401


def test_signature_for_another_method_is_refused(client: TestClient) -> None:
    headers = signed_headers("POST", "/ping")
    assert client.get("/ping", headers=headers).status_code == 401


def test_no_key_configured_refuses_everything() -> None:
    app = create_app(Settings(_env_file=None, app_env="development"), open_db=False)
    with TestClient(app) as no_key:
        headers = signed_headers("GET", "/ping", key="")
        assert no_key.get("/ping", headers=headers).status_code == 401


def test_health_is_public(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "ok"}


def test_a_copied_request_works_only_once(client: TestClient) -> None:
    headers = signed_headers("GET", "/ping")
    assert client.get("/ping", headers=headers).status_code == 200
    assert client.get("/ping", headers=headers).status_code == 401  # the same request again


def test_identical_requests_with_new_nonces_both_work(client: TestClient) -> None:
    at = int(time.time())
    for _ in range(2):  # same second, same path: only the nonce differs
        assert client.get("/ping", headers=signed_headers("GET", "/ping", at=at)).status_code == 200


def test_missing_or_bad_nonce_is_refused(client: TestClient) -> None:
    headers = signed_headers("GET", "/ping")
    del headers["X-Nonce"]
    assert client.get("/ping", headers=headers).status_code == 401
    for nonce in ("short", "x" * 65, "has spaces in it!!"):
        assert client.get("/ping", headers=signed_headers("GET", "/ping", nonce=nonce)
                          ).status_code == 401


def test_a_changed_nonce_breaks_the_signature(client: TestClient) -> None:
    headers = signed_headers("GET", "/ping")
    headers["X-Nonce"] = "another-nonce-0123456789"
    assert client.get("/ping", headers=headers).status_code == 401


def test_the_guard_forgets_old_nonces_and_stays_bounded(monkeypatch) -> None:
    from app.core import auth

    guard = auth.ReplayGuard(max_age_s=60)
    clock = [1000.0]
    monkeypatch.setattr(auth.time, "monotonic", lambda: clock[0])
    assert guard.first_use("a" * 16)
    assert not guard.first_use("a" * 16)
    clock[0] += 121  # past twice the signature life
    assert guard.first_use("a" * 16)
    monkeypatch.setattr(auth, "MAX_REMEMBERED", 3)
    for i in range(5):
        assert guard.first_use(f"nonce-number-{i:04d}")
    assert len(guard._seen) == 3
