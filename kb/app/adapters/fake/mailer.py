"""In-memory Mailer for tests: keeps (subject, text) of each email."""

from __future__ import annotations

from app.core.ports import Mailer


class FakeMailer(Mailer):
    def __init__(self, fail: Exception | None = None) -> None:
        self.sent: list[tuple[str, str]] = []
        self._fail = fail

    async def send(self, subject: str, text: str) -> None:
        if self._fail is not None:
            raise self._fail
        self.sent.append((subject, text))
