"""Base model for request bodies, shared by every feature."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class InputModel(BaseModel):
    """Base for every request body: an unknown field is rejected with a 422, never ignored.

    A typo such as "teamsize" for "team_size" must fail loudly instead of giving a wrong answer.
    Each field still sets its own limits (min, max, max_length, decimal places).
    """

    model_config = ConfigDict(extra="forbid")
