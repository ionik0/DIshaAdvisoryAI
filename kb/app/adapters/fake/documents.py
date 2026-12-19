"""Fake file reader and personal-detail remover for tests: no spaCy, no PDF parsing."""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Literal

from PIL import Image

from app.adapters.documents.reader import OcrReading, PageOcr
from app.core.ports import DocumentError, DocumentReader, PiiRedactor, Redacted

_EMAIL = re.compile(r"\S+@\S+")


class FakeReader(DocumentReader):
    """Treats every file as UTF-8 text; b"BAD" raises DocumentError."""

    def read(self, kind: str, data: bytes) -> str:
        if data == b"BAD":
            raise DocumentError("The PDF could not be read. It may be damaged.")
        return data.decode("utf-8")


class FakeRedactor(PiiRedactor):
    """Replaces emails only, and counts them. Remembers the keep names of each call."""

    def __init__(self) -> None:
        self.keeps: list[tuple[str, ...]] = []

    def redact(self, text: str, keep: Sequence[str] = ()) -> Redacted:
        self.keeps.append(tuple(keep))
        new, count = _EMAIL.subn("[EMAIL]", text)
        return Redacted(new, count)


class FakeOcr(PageOcr):
    """Gives the same reading for every picture and counts the pictures it was given."""

    def __init__(self, line: str = "Scanned plan: we sell seed kits.",
                 status: Literal["ok", "unclear", "no_text"] = "ok") -> None:
        self.reading = OcrReading(status, line if status == "ok" else "")
        self.pictures = 0

    def read(self, image: Image.Image) -> OcrReading:
        self.pictures += 1
        return self.reading
