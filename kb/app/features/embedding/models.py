"""Request and response of POST /embed (API contract in the KB plan)."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from app.core.models import InputModel

Text = Annotated[str, StringConstraints(min_length=1, max_length=4000, strip_whitespace=True)]


class EmbedRequest(InputModel):
    texts: list[Text] = Field(min_length=1, max_length=16)
    purpose: Literal["query", "document", "memory"]


class EmbedResponse(BaseModel):
    vectors: list[list[float]]
    dims: int
