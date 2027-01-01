"""KB adapter for the KnowledgeBase port, with httpx: the kb/ service's POST /retrieve, and
POST /privacy/hide, /privacy/restore and /privacy/delete for the DPDP deletion job,
POST /feedback for the Helpful and Wrong buttons, POST /ask (no caller now; kept for deep
research, docs/ANSWERS.md row 142), and
POST /documents and /documents/delete for the founder's own files.

Every request is signed the way the KB checks it (kb/app/core/auth.py, `sign`): headers
X-Timestamp (Unix seconds), X-Nonce (new for every request and every retry) and
X-Signature = hex HMAC-SHA256(key, "<timestamp>\\n<nonce>\\n<METHOD>\\n<path>\\n<sha256 of body>").
The key never travels, and the KB refuses a copied request (each nonce works once, 60 s at most).

Rule 29: HTTPS only (settings check KB_URL at startup), a time limit on every call, one retry on a
network error or a 5xx, and the reply checked against a strict shape before use. Nothing of the
question or the passages is logged. /ask is never retried: each call uses the KB's shared daily
cap and a model call, and it may take long (ASK_TIMEOUT_S). /documents is not retried either: a
file can take minutes to read (DOCUMENT_TIMEOUT_S). /documents/delete is safe to repeat.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import secrets
import time
from collections.abc import Sequence
from typing import Annotated, Any, Literal, TypeVar

import httpx
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from app.core.logging import request_trace
from app.core.ports import (
    KbAnswer,
    KbCitation,
    KbDocumentResult,
    KbFigure,
    KbPassage,
    KbProfile,
    KbResult,
    KnowledgeBase,
    KnowledgeBaseBusyError,
    KnowledgeBaseError,
    KnowledgeBaseLimitError,
    KnowledgeBaseUnreadableError,
)

log = logging.getLogger(__name__)

RETRIEVE_PATH = "/retrieve"
PRIVACY_PATH = "/privacy"  # + /hide, /restore or /delete
FEEDBACK_PATH = "/feedback"
ASK_PATH = "/ask"
# An /ask answer may search trusted web sites and call a model: about 2-15 s when tested.
ASK_TIMEOUT_S = 30.0
DOCUMENTS_PATH = "/documents"  # + /delete
# A fully scanned 25-page PDF takes up to about 2 minutes to read (kb/CLAUDE.md).
DOCUMENT_TIMEOUT_S = 180.0
DELETE_CONFIRM = "delete permanently"
MAX_RETRIES = 1  # one more try after a network error or a 5xx
MAX_UNREADABLE_CHARS = 300  # the KB's "can't read this file" sentence, as shown to the founder


def sign(key: str, timestamp: str, nonce: str, method: str, path: str, body: bytes) -> str:
    """The KB's signature, byte for byte the same as kb/app/core/auth.py `sign`."""
    message = f"{timestamp}\n{nonce}\n{method.upper()}\n{path}\n{hashlib.sha256(body).hexdigest()}"
    return hmac.new(key.encode(), message.encode(), hashlib.sha256).hexdigest()


# --- the reply's shape (only the fields we use; the KB may add more) ------------------------


class _Reply(BaseModel):
    model_config = ConfigDict(extra="ignore")


ReplyT = TypeVar("ReplyT", bound=_Reply)  # like Java's <R extends Reply>


def _parse(reply_type: type[ReplyT], data: Any) -> ReplyT:
    """The KB's JSON checked against the reply's shape (rule 29: replies are untrusted)."""
    try:
        return reply_type.model_validate(data)
    except ValidationError as exc:
        raise KnowledgeBaseError("unreadable reply") from exc


def _profile(profile: KbProfile) -> dict[str, Any]:
    """The business profile as the KB expects it in /retrieve and /ask."""
    return {
        "plan": profile.plan,
        "industry": profile.industry,
        "size": profile.size,
        "team_size": profile.team_size,
        "country": profile.country,
    }


class _Passage(_Reply):
    label: str = Field(min_length=3, max_length=300)
    chunk_id: str = Field(min_length=1, max_length=100)
    text: str = Field(max_length=6000)
    indicative: bool = False


class _Figure(_Reply):
    label: str = Field(min_length=3, max_length=300)
    metric: str = Field(max_length=200)
    value: str = Field(max_length=40)
    unit: str = Field(max_length=40)
    year: int = Field(ge=1900, le=2200)
    indicative: bool


class _RetrieveReply(_Reply):
    passages: list[_Passage] = Field(max_length=5)
    benchmarks: list[_Figure] = Field(default_factory=list, max_length=5)


class _FeedbackReply(_Reply):
    """The KB's answer to /feedback (kb feedback/models.py FeedbackResult)."""

    saved: int = Field(ge=0, le=10)


class _CitationReply(_Reply):
    label: str = Field(min_length=3, max_length=300)
    name: str = Field(max_length=300)
    url: str = Field(max_length=2000)


class _AskReply(_Reply):
    """The KB's answer to /ask (kb ask/models.py AskResponse); usage and request_id unused."""

    kind: Literal["sources", "general", "fixed"]
    answer: str = Field(min_length=1, max_length=4000)
    citations: list[_CitationReply] = Field(max_length=20)


def _safe_url(url: str) -> str:
    """The founder's browser shows this as a link, so only an https address is kept (a
    "javascript:" or "data:" link could run code); anything else becomes "" (no link)."""
    if url.startswith("https://") and not any(char.isspace() for char in url):
        return url
    return ""


def _unreadable_message(response: httpx.Response) -> str | None:
    """The KB's sentence for the founder from a 422 on /documents, or None when the 422 is about
    our request (then `detail` is a list of fields, not one sentence). The text is untrusted:
    characters that don't print are dropped and it is cut to MAX_UNREADABLE_CHARS. The frontend
    shows it as escaped text."""
    try:
        detail = response.json().get("detail")
    except (ValueError, AttributeError):
        return None
    if not isinstance(detail, str):
        return None
    text = "".join(char for char in detail if char.isprintable()).strip()
    if not text:
        return None
    return text[:MAX_UNREADABLE_CHARS]


class _DocumentReply(_Reply):
    """The KB's answer to /documents (kb documents/models.py UploadResult)."""

    document_id: str = Field(max_length=36)
    status: Literal["loaded", "needs_changes"]
    passages: int = Field(ge=0, le=100_000)
    personal_details_removed: int = Field(ge=0, le=1_000_000)
    flagged_lines: list[Annotated[str, StringConstraints(max_length=1000)]] = Field(max_length=50)


class _DocumentDeleteReply(_Reply):
    """The KB's answer to /documents/delete (kb documents/models.py DeleteResult)."""

    document_id: str = Field(max_length=36)
    passages: int = Field(ge=0)


class _PrivacyReply(_Reply):
    """The KB's answer to /privacy/hide, /restore and /delete (kb privacy/models.py)."""

    business_id: str = Field(max_length=36)
    action: Literal["hide", "restore", "delete"]
    passages: int = Field(ge=0)


class KbClient(KnowledgeBase):
    def __init__(
        self,
        base_url: str,
        api_key: str,
        timeout_s: float,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._key = api_key
        self._client = client or httpx.AsyncClient(base_url=base_url, timeout=timeout_s)

    async def retrieve(
        self,
        query: str,
        agent_role: str | None,
        business_id: str,
        profile: KbProfile,
        top_k: int,
        include_private: bool,
    ) -> KbResult:
        payload = {
            "query": query,
            "agent_role": agent_role,  # the KB needs it sent, even when null
            "business_id": business_id,
            "profile": _profile(profile),
            "top_k": top_k,
            "include_private": include_private,
            "include_benchmarks": True,
        }
        data = await self._post(RETRIEVE_PATH, payload)
        reply = _parse(_RetrieveReply, data)
        return KbResult(
            passages=tuple(
                KbPassage(label=p.label, chunk_id=p.chunk_id, text=p.text,
                          indicative=p.indicative)
                for p in reply.passages
            ),
            figures=tuple(
                KbFigure(label=f.label, metric=f.metric, value=f.value, unit=f.unit,
                         year=f.year, indicative=f.indicative)
                for f in reply.benchmarks
            ),
        )

    async def hide_business(self, business_id: str) -> int:
        return await self._privacy("hide", {"business_id": business_id})

    async def restore_business(self, business_id: str) -> int:
        return await self._privacy("restore", {"business_id": business_id})

    async def delete_business(self, business_id: str) -> int:
        # The KB refuses a delete without these exact words, so a hide or restore request
        # sent to the wrong path can never delete anything (kb/CLAUDE.md, "Delete code").
        payload = {"business_id": business_id, "confirm": DELETE_CONFIRM}
        return await self._privacy("delete", payload)

    async def send_feedback(
        self, business_id: str, chunk_ids: Sequence[str], verdict: str, note: str | None
    ) -> int:
        payload: dict[str, Any] = {
            "business_id": business_id,
            "chunk_ids": list(chunk_ids),
            "verdict": verdict,
        }
        if note is not None:
            payload["note"] = note
        data = await self._post(FEEDBACK_PATH, payload)
        return _parse(_FeedbackReply, data).saved

    async def ask(self, query: str, business_id: str, profile: KbProfile) -> KbAnswer:
        payload = {
            "query": query,
            "business_id": business_id,
            "agent_role": None,  # an /ask question has no executive
            "profile": _profile(profile),
            "include_private": True,  # the founder's own files may answer their question
        }
        data = await self._post(ASK_PATH, payload, retries=0, timeout_s=ASK_TIMEOUT_S)
        reply = _parse(_AskReply, data)
        return KbAnswer(
            kind=reply.kind,
            answer=reply.answer,
            citations=tuple(
                KbCitation(label=c.label, name=c.name, url=_safe_url(c.url))
                for c in reply.citations
            ),
        )

    async def upload_document(
        self,
        business_id: str,
        document_id: str,
        file_name: str,
        kind: str,
        content_base64: str,
        keep_names: Sequence[str],
    ) -> KbDocumentResult:
        payload = {
            "business_id": business_id,
            "document_id": document_id,
            "file_name": file_name,
            "kind": kind,
            "country": "IN",  # all businesses are in India for now
            "keep_names": list(keep_names),
            "content": content_base64,
        }
        data = await self._post(DOCUMENTS_PATH, payload, retries=0, timeout_s=DOCUMENT_TIMEOUT_S)
        reply = _parse(_DocumentReply, data)
        if reply.document_id != document_id:
            raise KnowledgeBaseError("reply does not match the request")
        return KbDocumentResult(
            status=reply.status,
            passages=reply.passages,
            personal_details_removed=reply.personal_details_removed,
            flagged_lines=tuple(reply.flagged_lines),
        )

    async def delete_document(self, business_id: str, document_id: str) -> int:
        # The KB refuses a delete without these exact words (kb/CLAUDE.md, "Delete code").
        payload = {"business_id": business_id, "document_id": document_id,
                   "confirm": DELETE_CONFIRM}
        data = await self._post(f"{DOCUMENTS_PATH}/delete", payload)
        reply = _parse(_DocumentDeleteReply, data)
        if reply.document_id != document_id:
            raise KnowledgeBaseError("reply does not match the request")
        return reply.passages

    async def _privacy(
        self, action: Literal["hide", "restore", "delete"], payload: dict[str, str]
    ) -> int:
        """One /privacy/<action> call. The reply must name the same business and action, so a
        mixed-up reply is never taken as a success. All three are safe to retry."""
        data = await self._post(f"{PRIVACY_PATH}/{action}", payload)
        reply = _parse(_PrivacyReply, data)
        if reply.business_id != payload["business_id"] or reply.action != action:
            raise KnowledgeBaseError("reply does not match the request")
        return reply.passages

    async def _post(
        self,
        path: str,
        payload: dict[str, Any],
        *,
        retries: int = MAX_RETRIES,
        timeout_s: float | None = None,
    ) -> Any:
        """One signed POST, with up to `retries` more tries. Each try is signed again, with a
        new nonce. `timeout_s` replaces the client's time limit for this call only."""
        body = json.dumps(payload, separators=(",", ":")).encode()
        timeout = httpx.USE_CLIENT_DEFAULT if timeout_s is None else timeout_s
        attempt = 0
        while True:  # ends by returning or raising; at most retries + 1 tries
            started = time.perf_counter()
            try:
                headers = self._headers(path, body)  # signed again on every try
                response = await self._client.post(path, content=body, headers=headers,
                                                   timeout=timeout)
            except httpx.HTTPError as exc:  # timeout, connection refused, ...
                log.warning("kb call", extra={"kb_path": path, "attempt": attempt + 1,
                                              "outcome": type(exc).__name__,
                                              "ms": round((time.perf_counter() - started) * 1000)})
                if attempt >= retries:
                    raise KnowledgeBaseError("kb unreachable") from exc
                attempt += 1
                continue
            log.info("kb call", extra={"kb_path": path, "attempt": attempt + 1,
                                      "status": response.status_code,
                                      "ms": round((time.perf_counter() - started) * 1000)})
            if response.status_code >= 500 and attempt < retries:
                attempt += 1
                continue
            if response.status_code != 200:
                # 401: wrong key or clock; 422: a request we built wrong. Never retried.
                log.warning("kb refused", extra={"status": response.status_code})
                if response.status_code == 429:  # /ask: the shared daily cap is used up
                    raise KnowledgeBaseLimitError("kb 429")
                if response.status_code == 503:  # /ask: the answer model is busy
                    raise KnowledgeBaseBusyError("kb 503")
                if response.status_code == 422 and path == DOCUMENTS_PATH:
                    message = _unreadable_message(response)
                    if message is not None:  # the KB could not read the founder's file
                        raise KnowledgeBaseUnreadableError(message)
                raise KnowledgeBaseError(f"kb {response.status_code}")
            try:
                return response.json()
            except ValueError as exc:
                raise KnowledgeBaseError("unreadable reply") from exc

    def _headers(self, path: str, body: bytes) -> dict[str, str]:
        timestamp = str(int(time.time()))
        nonce = secrets.token_urlsafe(16)  # 22 characters of A-Z a-z 0-9 - _
        headers = {
            "Content-Type": "application/json",
            "X-Timestamp": timestamp,
            "X-Nonce": nonce,
            "X-Signature": sign(self._key, timestamp, nonce, "POST", path, body),
        }
        if trace_id := request_trace.get():
            headers["X-Disha-Trace-ID"] = trace_id
        return headers

    async def close(self) -> None:
        await self._client.aclose()
