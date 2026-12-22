"""KB adapter for the KnowledgeBase port, with httpx: the kb/ service's POST /retrieve, and
POST /privacy/hide, /privacy/restore and /privacy/delete for the DPDP deletion job, and
POST /feedback for the Helpful and Wrong buttons.

Every request is signed the way the KB checks it (kb/app/core/auth.py, `sign`): headers
X-Timestamp (Unix seconds), X-Nonce (new for every request and every retry) and
X-Signature = hex HMAC-SHA256(key, "<timestamp>\\n<nonce>\\n<METHOD>\\n<path>\\n<sha256 of body>").
The key never travels, and the KB refuses a copied request (each nonce works once, 60 s at most).

Rule 29: HTTPS only (settings check KB_URL at startup), a time limit on every call, one retry on a
network error or a 5xx, and the reply checked against a strict shape before use. Nothing of the
question or the passages is logged.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import secrets
import time
from collections.abc import Sequence
from typing import Any, Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.core.ports import (
    KbFigure,
    KbPassage,
    KbProfile,
    KbResult,
    KnowledgeBase,
    KnowledgeBaseError,
)

log = logging.getLogger(__name__)

RETRIEVE_PATH = "/retrieve"
PRIVACY_PATH = "/privacy"  # + /hide, /restore or /delete
FEEDBACK_PATH = "/feedback"
DELETE_CONFIRM = "delete permanently"
MAX_RETRIES = 1  # one more try after a network error or a 5xx


def sign(key: str, timestamp: str, nonce: str, method: str, path: str, body: bytes) -> str:
    """The KB's signature, byte for byte the same as kb/app/core/auth.py `sign`."""
    message = f"{timestamp}\n{nonce}\n{method.upper()}\n{path}\n{hashlib.sha256(body).hexdigest()}"
    return hmac.new(key.encode(), message.encode(), hashlib.sha256).hexdigest()


# --- the reply's shape (only the fields we use; the KB may add more) ------------------------


class _Reply(BaseModel):
    model_config = ConfigDict(extra="ignore")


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
            "profile": {
                "plan": profile.plan,
                "industry": profile.industry,
                "size": profile.size,
                "team_size": profile.team_size,
                "country": profile.country,
            },
            "top_k": top_k,
            "include_private": include_private,
            "include_benchmarks": True,
        }
        data = await self._post(RETRIEVE_PATH, payload)
        try:
            reply = _RetrieveReply.model_validate(data)
        except ValidationError as exc:
            raise KnowledgeBaseError("unreadable reply") from exc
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
        try:
            return _FeedbackReply.model_validate(data).saved
        except ValidationError as exc:
            raise KnowledgeBaseError("unreadable reply") from exc

    async def _privacy(
        self, action: Literal["hide", "restore", "delete"], payload: dict[str, str]
    ) -> int:
        """One /privacy/<action> call. The reply must name the same business and action, so a
        mixed-up reply is never taken as a success. All three are safe to retry."""
        data = await self._post(f"{PRIVACY_PATH}/{action}", payload)
        try:
            reply = _PrivacyReply.model_validate(data)
        except ValidationError as exc:
            raise KnowledgeBaseError("unreadable reply") from exc
        if reply.business_id != payload["business_id"] or reply.action != action:
            raise KnowledgeBaseError("reply does not match the request")
        return reply.passages

    async def _post(self, path: str, payload: dict[str, Any]) -> Any:
        """One signed POST, with one retry. Each try is signed again, with a new nonce."""
        body = json.dumps(payload, separators=(",", ":")).encode()
        attempt = 0
        while True:  # ends by returning or raising; at most MAX_RETRIES + 1 tries
            try:
                headers = self._headers(path, body)  # signed again on every try
                response = await self._client.post(path, content=body, headers=headers)
            except httpx.HTTPError as exc:  # timeout, connection refused, ...
                if attempt == MAX_RETRIES:
                    raise KnowledgeBaseError("kb unreachable") from exc
                attempt += 1
                continue
            if response.status_code >= 500 and attempt < MAX_RETRIES:
                attempt += 1
                continue
            if response.status_code != 200:
                # 401: wrong key or clock; 422: a request we built wrong. Never retried.
                log.warning("kb refused", extra={"status": response.status_code})
                raise KnowledgeBaseError(f"kb {response.status_code}")
            try:
                return response.json()
            except ValueError as exc:
                raise KnowledgeBaseError("unreadable reply") from exc

    def _headers(self, path: str, body: bytes) -> dict[str, str]:
        timestamp = str(int(time.time()))
        nonce = secrets.token_urlsafe(16)  # 22 characters of A-Z a-z 0-9 - _
        return {
            "Content-Type": "application/json",
            "X-Timestamp": timestamp,
            "X-Nonce": nonce,
            "X-Signature": sign(self._key, timestamp, nonce, "POST", path, body),
        }

    async def close(self) -> None:
        await self._client.aclose()
