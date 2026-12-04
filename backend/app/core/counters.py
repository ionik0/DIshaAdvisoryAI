"""FastAPI dependency for the counter store (Redis), opened at startup."""

from __future__ import annotations

from fastapi import Request

from app.core.ports import Counters


def get_counters(request: Request) -> Counters:
    """The app's Counters. Tests replace it with ``app.dependency_overrides[get_counters]``."""
    return request.app.state.counters
