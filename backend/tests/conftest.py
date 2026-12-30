"""Shared test setup.

CLAUDE.md Rule 0: tests never touch a real database. Any DB settings from the shell or
backend/.env are blanked here, before the app is imported (env vars win over the .env file).
Clerk settings point at a made-up test instance (tests/clerk_test_keys.py).
Only the optional live test (tests/adapters/oracle/test_live.py) reads its own DB_TEST_*
settings, and it refuses any user whose name doesn't end in _TEST.
"""

import json
import os

import pytest

from tests import clerk_test_keys

for _db in ("ALPHA", "SESSIONS", "MAINT"):
    for _part in ("DSN", "USER", "PASSWORD"):
        os.environ[f"DB_{_db}_{_part}"] = ""

# Redis: a closed local port, so no test can reach a real Redis. Tests that need counters use
# FakeCounters through app.dependency_overrides.
os.environ["REDIS_URL"] = "redis://127.0.0.1:1/0"

# Models: a made-up key, so no test can call Groq. Tests use FakeLLM through dependency overrides.
os.environ["GROQ_API_KEY"] = "gsk_test_not_a_real_key"
# The same for Amazon Bedrock (paid plans), so no test can call it with a real key.
os.environ["BEDROCK_API_KEY"] = "bedrock_test_not_a_real_key"

# Payments: off, so no test can reach Razorpay. Tests use FakePaymentGateway.
for _part in ("KEY_ID", "KEY_SECRET", "WEBHOOK_SECRET"):
    os.environ[f"RAZORPAY_{_part}"] = ""

# Knowledge base: off, so no test can reach a real KB. Tests use FakeKnowledgeBase.
os.environ["KB_URL"] = ""
os.environ["KB_API_KEY"] = ""

# Sign-in uses the made-up test Clerk instance, never real keys from the shell or .env.
os.environ["CLERK_JWT_KEY"] = clerk_test_keys.PUBLIC_PEM
os.environ["CLERK_ISSUER"] = clerk_test_keys.ISSUER
os.environ["CLERK_AUTHORIZED_PARTIES"] = json.dumps([clerk_test_keys.FRONTEND])


@pytest.fixture
def anyio_backend() -> str:
    """Async tests (marked @pytest.mark.anyio) run on asyncio, like the app."""
    return "asyncio"
