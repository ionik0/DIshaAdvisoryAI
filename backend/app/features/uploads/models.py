"""Models for uploads: a founder's own files, read by the KB and used for that business only."""

from __future__ import annotations

import base64
import binascii
from datetime import datetime
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints, field_validator, model_validator

from app.core.models import InputModel
from app.features.uploads.config import MAX_BASE64_CHARS, MAX_FILE_BYTES


class DocumentKind(StrEnum):
    PDF = "pdf"
    DOCX = "docx"
    TXT = "txt"
    CSV = "csv"
    JPG = "jpg"
    PNG = "png"


class DocumentStatus(StrEnum):
    READING = "reading"  # the KB is reading it
    LOADED = "loaded"  # stored for this business; the board and quick questions can use it
    NEEDS_CHANGES = "needs_changes"  # nothing stored: some lines look like instructions to the AI
    FAILED = "failed"  # could not be read; remove it and try again


# The file name endings allowed for each kind.
_ENDINGS: dict[DocumentKind, tuple[str, ...]] = {
    DocumentKind.PDF: (".pdf",),
    DocumentKind.DOCX: (".docx",),
    DocumentKind.TXT: (".txt",),
    DocumentKind.CSV: (".csv",),
    DocumentKind.JPG: (".jpg", ".jpeg"),
    DocumentKind.PNG: (".png",),
}
# How each binary kind starts ("magic bytes"), so a file can't pretend to be another kind.
_STARTS: dict[DocumentKind, bytes] = {
    DocumentKind.PDF: b"%PDF-",
    DocumentKind.DOCX: b"PK\x03\x04",  # a DOCX file is a ZIP file
    DocumentKind.JPG: b"\xff\xd8\xff",
    DocumentKind.PNG: b"\x89PNG\r\n\x1a\n",
}

FileName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class UploadInput(InputModel):
    """POST /api/businesses/{business_id}/documents. `content` is the whole file in standard
    base64 (at most 10 MB once decoded)."""

    file_name: FileName = Field(examples=["menu-and-prices.pdf"])
    kind: DocumentKind
    content: str = Field(min_length=4, max_length=MAX_BASE64_CHARS)

    @field_validator("file_name")
    @classmethod
    def _plain_name(cls, value: str) -> str:
        """A name only: no folders and no control characters."""
        if "/" in value or "\\" in value or any(ord(char) < 32 for char in value):
            raise ValueError("must be a file name only")
        return value

    @model_validator(mode="after")
    def _real_file_of_that_kind(self) -> UploadInput:
        """Strict base64, at most 10 MB, a name ending that fits the kind, and content that looks
        like that kind. Nothing is guessed or fixed (rule 22)."""
        if not self.file_name.lower().endswith(_ENDINGS[self.kind]):
            raise ValueError("the file name does not end like a file of this kind")
        try:
            data = base64.b64decode(self.content, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ValueError("content must be the file in standard base64") from exc
        if not data:
            raise ValueError("the file is empty")
        if len(data) > MAX_FILE_BYTES:
            raise ValueError("the file is larger than 10 MB")
        start = _STARTS.get(self.kind)
        if start is not None and not data.startswith(start):
            raise ValueError("the content is not a file of this kind")
        if start is None:  # txt and csv: readable text
            if b"\x00" in data:
                raise ValueError("the content is not a text file")
            try:
                data.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise ValueError("a text file must be in UTF-8") from exc
        return self

    def size_bytes(self) -> int:
        """The decoded size, worked out from the base64 length (already checked above)."""
        padding = len(self.content) - len(self.content.rstrip("="))
        return len(self.content) // 4 * 3 - padding


class DocumentOut(BaseModel):
    """One uploaded file, as the API returns it."""

    document_id: str
    file_name: str
    kind: DocumentKind
    size_bytes: int
    status: DocumentStatus
    passages: int | None  # stored passages, once loaded
    flagged_lines: list[str]  # what to remove when the status is needs_changes
    message: str | None  # why a failed file could not be read, as the KB wrote it (or None)
    created_at: datetime


class DocumentsOut(BaseModel):
    """The business's files, and whether this founder's plan may upload more."""

    can_upload: bool
    max_files: int
    documents: list[DocumentOut]
