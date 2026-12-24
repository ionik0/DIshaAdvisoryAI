"""Fake knowledge base for tests: answers from a queue the test fills, and records every call.

    kb = FakeKnowledgeBase()
    kb.answers.append(KbResult(passages=(...,)))       # the next retrieve returns this
    kb.answers.append(KnowledgeBaseError("kb down"))   # or raises this
With an empty queue it finds nothing.

The privacy calls (hide, restore, delete) have their own queue and record:
    kb.privacy_answers.append(KnowledgeBaseError("kb down"))  # the next privacy call raises
    assert kb.privacy_calls == [("delete", "b" * 32)]
With an empty queue each one answers 0 passages.

Feedback works the same way: kb.feedback_answers and kb.feedback_calls (FeedbackCall).
With an empty queue it answers that every passage was saved.

Quick questions too: kb.ask_answers (KbAnswer or an Exception) and kb.ask_calls (AskCall).
With an empty queue it answers kind "sources" with one cited SAMPLE source.

Uploads: kb.document_answers (KbDocumentResult or an Exception) and kb.document_calls
(DocumentCall); with an empty queue a file is "loaded" with 3 passages. Deletes:
kb.document_delete_answers (int or an Exception) and kb.document_deletes ((business_id,
document_id)); with an empty queue 3 passages are deleted.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from app.core.ports import (
    KbAnswer,
    KbCitation,
    KbDocumentResult,
    KbProfile,
    KbResult,
    KnowledgeBase,
)

SAMPLE_ANSWER = KbAnswer(
    kind="sources",
    answer="SAMPLE answer: register for GST once turnover crosses the limit [Guides: SAMPLE].",
    citations=(KbCitation(label="[Guides: SAMPLE]", name="SAMPLE guide",
                          url="https://example.org/guide"),),
)


@dataclass(frozen=True)
class KbCall:
    query: str
    agent_role: str | None
    business_id: str
    profile: KbProfile
    top_k: int
    include_private: bool


@dataclass(frozen=True)
class AskCall:
    query: str
    business_id: str
    profile: KbProfile


@dataclass(frozen=True)
class DocumentCall:
    business_id: str
    document_id: str
    file_name: str
    kind: str
    content_base64: str
    keep_names: tuple[str, ...]


@dataclass(frozen=True)
class FeedbackCall:
    business_id: str
    chunk_ids: tuple[str, ...]
    verdict: str
    note: str | None


class FakeKnowledgeBase(KnowledgeBase):
    def __init__(self) -> None:
        self.calls: list[KbCall] = []
        self.answers: deque[Any] = deque()
        self.privacy_calls: list[tuple[str, str]] = []  # (action, business_id), in order
        self.privacy_answers: deque[Any] = deque()  # int (passages) or an Exception
        self.feedback_calls: list[FeedbackCall] = []
        self.feedback_answers: deque[Any] = deque()  # int (saved) or an Exception
        self.ask_calls: list[AskCall] = []
        self.ask_answers: deque[Any] = deque()  # KbAnswer or an Exception
        self.document_calls: list[DocumentCall] = []
        self.document_answers: deque[Any] = deque()  # KbDocumentResult or an Exception
        self.document_deletes: list[tuple[str, str]] = []  # (business_id, document_id)
        self.document_delete_answers: deque[Any] = deque()  # int or an Exception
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

    async def send_feedback(
        self, business_id: str, chunk_ids: Sequence[str], verdict: str, note: str | None
    ) -> int:
        self.feedback_calls.append(FeedbackCall(business_id, tuple(chunk_ids), verdict, note))
        answer = self.feedback_answers.popleft() if self.feedback_answers else len(chunk_ids)
        if isinstance(answer, Exception):
            raise answer
        return answer

    async def ask(self, query: str, business_id: str, profile: KbProfile) -> KbAnswer:
        self.ask_calls.append(AskCall(query, business_id, profile))
        answer = self.ask_answers.popleft() if self.ask_answers else SAMPLE_ANSWER
        if isinstance(answer, Exception):
            raise answer
        return answer

    async def upload_document(
        self,
        business_id: str,
        document_id: str,
        file_name: str,
        kind: str,
        content_base64: str,
        keep_names: Sequence[str],
    ) -> KbDocumentResult:
        self.document_calls.append(DocumentCall(business_id, document_id, file_name, kind,
                                                content_base64, tuple(keep_names)))
        default = KbDocumentResult(status="loaded", passages=3, personal_details_removed=1)
        answer = self.document_answers.popleft() if self.document_answers else default
        if isinstance(answer, Exception):
            raise answer
        return answer

    async def delete_document(self, business_id: str, document_id: str) -> int:
        self.document_deletes.append((business_id, document_id))
        answer = self.document_delete_answers.popleft() if self.document_delete_answers else 3
        if isinstance(answer, Exception):
            raise answer
        return answer

    def _privacy(self, action: str, business_id: str) -> int:
        self.privacy_calls.append((action, business_id))
        answer = self.privacy_answers.popleft() if self.privacy_answers else 0
        if isinstance(answer, Exception):
            raise answer
        return answer

    async def close(self) -> None:
        self.closed = True
