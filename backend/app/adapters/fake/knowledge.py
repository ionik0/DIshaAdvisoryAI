"""Fake knowledge base for tests: answers from a queue the test fills, and records every call.

    kb = FakeKnowledgeBase()
    kb.answers.append(KbResult(passages=(...,)))       # the next call returns this
    kb.answers.append(KnowledgeBaseError("kb down"))   # or raises this
With an empty queue it finds nothing.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Any

from app.core.ports import KbProfile, KbResult, KnowledgeBase


@dataclass(frozen=True)
class KbCall:
    query: str
    agent_role: str | None
    business_id: str
    profile: KbProfile
    top_k: int
    include_private: bool


class FakeKnowledgeBase(KnowledgeBase):
    def __init__(self) -> None:
        self.calls: list[KbCall] = []
        self.answers: deque[Any] = deque()
        self.closed = False

    async def retrieve(
        self,
        query: str,
        agent_role: str | None,
        business_id: str,
        profile: KbProfile,
        top_k: int,
        include_private: bool,
    ) -> KbResult:
        self.calls.append(KbCall(query, agent_role, business_id, profile, top_k, include_private))
        answer = self.answers.popleft() if self.answers else KbResult()
        if isinstance(answer, Exception):
            raise answer
        return answer

    async def close(self) -> None:
        self.closed = True
