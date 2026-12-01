"""Shared test setup.

CLAUDE.md Rule 0: tests never touch a real database. Any DB settings from the shell or
backend/.env are blanked here, before the app is imported (env vars win over the .env file).
Only the optional live test (tests/adapters/oracle/test_live.py) reads its own DB_TEST_*
settings, and it refuses any user whose name doesn't end in _TEST.
"""

import os

import pytest

for _db in ("ALPHA", "STAGE1", "STAGE2", "STAGE3", "STAGE4", "MAINT"):
    for _part in ("DSN", "USER", "PASSWORD"):
        os.environ[f"DB_{_db}_{_part}"] = ""


@pytest.fixture
def anyio_backend() -> str:
    """Async tests (marked @pytest.mark.anyio) run on asyncio, like the app."""
    return "asyncio"
