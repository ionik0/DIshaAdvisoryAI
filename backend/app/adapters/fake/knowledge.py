"""Fake knowledge base for tests: answers from a queue the test fills, and records every call.

    kb = FakeKnowledgeBase()
    kb.answers.append(KbResult(passages=(...,)))       # the next retrieve returns this
    kb.answers.append(KnowledgeBaseError("kb down"))   # or raises this
With an empty queue it finds nothing.

The privacy calls (hide, restore, delete) have their own queue and record:
    kb.privacy_answers.append(KnowledgeBaseError("kb down"))  # the next privacy call raises
    assert kb.privacy_calls == [("delete", "b" * 32)]
With an empty queue each one answers 0 passages.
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
        self.privacy_calls: list[tuple[str, str]] = []  # (action, business_id), in order
        self.privacy_answers: deque[Any] = deque()  # int (passages) or an Exception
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

    async def hide_business(self, business_id: str) -> int:
        return self._privacy("hide", business_id)

    async def restore_business(self, business_id: str) -> int:
        return self._privacy("restore", business_id)

    async def delete_business(self, business_id: str) -> int:
        return self._privacy("delete", business_id)

    def _privacy(self, action: str, business_id: str) -> int:
        self.privacy_calls.append((action, business_id))
        answer = self.privacy_answers.popleft() if self.privacy_answers else 0
        if isinstance(answer, Exception):
            raise answer
        return answer

    async def close(self) -> None:
        self.closed = True
