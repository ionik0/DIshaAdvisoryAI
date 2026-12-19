"""Request and response of POST /documents (a founder's own file, private to their business)."""

from __future__ import annotations

import base64
import binascii
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, field_validator

from app.core.models import BUSINESS_ID, InputModel
from app.core.vocab import COUNTRIES

MAX_FILE_BYTES = 10 * 1024 * 1024  # 10 MB per file (decided 2026-12-19)
MAX_BASE64_CHARS = (MAX_FILE_BYTES + 2) // 3 * 4
UUID4 = r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$"


class UploadRequest(InputModel):
    business_id: str = Field(pattern=BUSINESS_ID)
    document_id: str = Field(pattern=UUID4)  # made by the backend; one per uploaded file
    file_name: Annotated[str, StringConstraints(min_length=1, max_length=200,
                                                strip_whitespace=True)]
    kind: Literal["pdf", "docx", "txt", "csv", "jpg", "png"]
    country: str = Field(default="IN", min_length=2, max_length=2)  # the business's country
    # The business's own business and product names, sent by the backend: never hidden as names.
    keep_names: list[Annotated[str, StringConstraints(min_length=1, max_length=100,
                                                      strip_whitespace=True)]] = Field(
        default_factory=list, max_length=10)
    content: Annotated[str, StringConstraints(min_length=4, max_length=MAX_BASE64_CHARS)]

    @field_validator("content")
    @classmethod
    def _strict_base64(cls, value: str) -> str:
        """Only well-formed base64 is accepted; nothing is skipped or guessed (rule 22)."""
        try:
            size = len(base64.b64decode(value, validate=True))
        except (binascii.Error, ValueError) as exc:
            raise ValueError("must be the file in standard base64") from exc
        if size > MAX_FILE_BYTES:  # the character limit alone lets up to 2 extra bytes through
            raise ValueError("the file is larger than 10 MB")
        return value

    def file_bytes(self) -> bytes:
        return base64.b64decode(self.content, validate=True)

    @field_validator("country")
    @classmethod
    def _iso_country(cls, value: str) -> str:
        value = value.upper()
        if value not in COUNTRIES:
            raise ValueError("must be an ISO 3166-1 alpha-2 code, e.g. IN")
        return value


class UploadResult(BaseModel):
    document_id: str
    status: Literal["loaded", "needs_changes"]
    passages: int  # how many passages were stored (0 when changes are needed)
    personal_details_removed: int
    flagged_lines: list[str]  # lines that look like instructions to the AI; empty when loaded


class DeleteRequest(InputModel):
    """The founder removed one file. After this the same file can be uploaded again."""

    business_id: str = Field(pattern=BUSINESS_ID)
    document_id: str = Field(pattern=UUID4)
    # Must be typed out, so no other call sent to this path by mistake can delete anything.
    confirm: Literal["delete permanently"]


class DeleteResult(BaseModel):
    document_id: str
    passages: int  # passages deleted (0 if the file was not stored or already deleted)
    feedback: int  # feedback rows on those passages deleted
