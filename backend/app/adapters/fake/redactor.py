"""Fake Redactor for tests: replaces a fixed list of strings and records what it saw.

    redactor = FakeRedactor({"Asha Rao": "<PERSON>"})

Text containing one of `foreign` counts as another language (the real check is in
app/adapters/presidio/language.py and has its own tests).
"""

from __future__ import annotations

from app.core.ports import Redactor


class FakeRedactor(Redactor):
    def __init__(
        self, replacements: dict[str, str] | None = None, foreign: tuple[str, ...] = ()
    ) -> None:
        self.replacements = replacements or {}
        self.foreign = foreign
        self.seen: list[str] = []

    async def redact(self, text: str) -> str:
        self.seen.append(text)
        for secret, tag in self.replacements.items():
            text = text.replace(secret, tag)
        return text

    async def other_language(self, text: str) -> bool:
        return any(marker in text for marker in self.foreign)
