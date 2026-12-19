"""Shared test setup. Rule 0 / K17: tests never touch a real database or real keys.

DB and key settings from the shell or kb/.env are blanked before the app is imported (env vars
win over the .env file), and test apps are built with open_db=False.
"""

import os
import secrets
import time

import pytest
from fastapi.testclient import TestClient

for _name in (
    "DB_KB_DSN", "DB_KB_READ_USER", "DB_KB_READ_PASSWORD", "DB_KB_WRITE_USER",
    "DB_KB_WRITE_PASSWORD", "DB_KB_OWNER_USER", "DB_KB_OWNER_PASSWORD", "KB_API_KEY",
    "TAVILY_API_KEY", "DATA_GOV_IN_API_KEY", "SEC_CONTACT_EMAIL", "GROQ_API_KEY",
):
    os.environ[_name] = ""
os.environ["APP_ENV"] = "development"

from app.core.auth import sign  # noqa: E402
from app.core.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402

TEST_KEY = "test-key-not-real-0123456789abcdefghij"


def signed_headers(method: str, path: str, body: bytes = b"", key: str = TEST_KEY,
                   at: int | None = None, nonce: str | None = None) -> dict[str, str]:
    """Headers the backend's KB client would send: a fresh nonce on every call."""
    timestamp = str(at if at is not None else int(time.time()))
    nonce = nonce or secrets.token_urlsafe(16)
    return {"X-Timestamp": timestamp, "X-Nonce": nonce,
            "X-Signature": sign(key, timestamp, nonce, method, path, body)}


@pytest.fixture
def settings() -> Settings:
    return Settings(_env_file=None, app_env="development", kb_api_key=TEST_KEY)


@pytest.fixture
def client(settings: Settings) -> TestClient:
    with TestClient(create_app(settings, open_db=False)) as test_client:
        yield test_client


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"
