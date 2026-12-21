"""Base model for request bodies."""

from __future__ import annotations

import datetime as dt
from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints


class InputModel(BaseModel):
    """Every request body extends this: an unknown field is a 422, never silently ignored.
    Each field still sets its own limits (max_length, ge, le)."""

    model_config = ConfigDict(extra="forbid")


BUSINESS_ID = r"^[A-Za-z0-9_-]{1,36}$"
# A random UUID (version 4), as made by uuid.uuid4(): document IDs and passage IDs.
UUID4 = r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$"
"""The backend's business ID (it creates them in Alpha); used by retrieval and documents."""


QUESTION = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
"""A founder's question (/retrieve, /ask): trimmed, never blank, at most 2,000 characters."""

INDIA = dt.timezone(dt.timedelta(hours=5, minutes=30))
"""Dates in the KB are Indian dates: content expires and daily caps restart at midnight IST."""


def india_today() -> dt.date:
    return dt.datetime.now(INDIA).date()
