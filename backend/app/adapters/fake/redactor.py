"""Fake Redactor for tests: replaces a fixed list of strings and records what it saw.

    redactor = FakeRedactor({"Asha Rao": "<PERSON>"})
"""

from __future__ import annotations

from app.core.ports import Redactor


class FakeRedactor(Redactor):
    def __init__(self, replacements: dict[str, str] | None = None) -> None:
        self.replacements = replacements or {}
        self.seen: list[str] = []

    async def redact(self, text: str) -> str:
        self.seen.append(text)
        for secret, tag in self.replacements.items():
            text = text.replace(secret, tag)
        return text
