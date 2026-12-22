"""Fake LLM for tests: answers from a queue the test fills, and records every call.

    llm = FakeLLM()
    llm.answers.append('{"summary": "..."}')   # the next call returns this text
    llm.answers.append(LLMBusyError("groq 429"))  # or raises this
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Any

from app.core.ports import LLM, LLMReply, Reasoning


@dataclass(frozen=True)
class LLMCall:
    model: str
    system: str
    user: str
    max_tokens: int
    json_mode: bool
    reasoning: Reasoning | None = None


class FakeLLM(LLM):
    def __init__(self) -> None:
        self.calls: list[LLMCall] = []
        self.answers: deque[Any] = deque()
        self.closed = False

    async def complete(
        self,
        model: str,
        system: str,
        user: str,
        max_tokens: int,
        json_mode: bool,
        reasoning: Reasoning | None = None,
    ) -> LLMReply:
        self.calls.append(LLMCall(model, system, user, max_tokens, json_mode, reasoning))
        answer = self.answers.popleft() if self.answers else "{}"
        if isinstance(answer, Exception):
            raise answer
        return LLMReply(text=answer, model=model, input_tokens=len(user) // 4, output_tokens=10)

    async def close(self) -> None:
        self.closed = True
