"""Fake answer model: gives the replies a test queues, records each prompt (tests only)."""

from __future__ import annotations

from collections.abc import Sequence

from app.core.ports import AnswerModel, ModelReply


class FakeAnswerModel(AnswerModel):
    def __init__(self, replies: Sequence[str] = (), error: Exception | None = None) -> None:
        self.replies = list(replies)
        self.error = error
        self.prompts: list[tuple[str, str]] = []
        self.closed = False

    async def answer(self, system: str, user: str, max_tokens: int) -> ModelReply:
        self.prompts.append((system, user))
        if self.error is not None:
            raise self.error
        return ModelReply(text=self.replies.pop(0), model="fake-model", input_tokens=100,
                          output_tokens=20)

    async def close(self) -> None:
        self.closed = True
