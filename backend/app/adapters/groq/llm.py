"""Groq adapter for the LLM port: chat completions over its OpenAI-style HTTPS API, with httpx.

No SDK: one small client we control (CLAUDE.md rule 29): HTTPS only, a time limit on every call,
a capped number of retries on 5xx and network errors (waiting for `retry-after`, at most 30 s),
no retry on 429 (the free-tier limit: fail fast, passing on Groq's wait so the founder is told
roughly when to come back), and the reply treated as untrusted input.
Nothing of the prompt or the reply is logged.
"""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Any

import httpx

from app.core.ports import LLM, LLMBusyError, LLMError, LLMOutputError, LLMReply, Reasoning

log = logging.getLogger(__name__)

MAX_WAIT_S = 30.0  # never sleep longer than this between retries
MAX_LIMIT_WAIT_S = 86_400.0  # a 429 wait longer than a day is not believed (untrusted header)


class GroqLLM(LLM):
    def __init__(
        self,
        api_key: str,
        base_url: str,
        timeout_s: float,
        max_retries: int,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._max_retries = max_retries
        self._client = client or httpx.AsyncClient(
            base_url=base_url,
            timeout=timeout_s,
            headers={"Authorization": f"Bearer {api_key}"},
        )

    async def complete(
        self,
        model: str,
        system: str,
        user: str,
        max_tokens: int,
        json_mode: bool,
        reasoning: Reasoning | None = None,
    ) -> LLMReply:
        body: dict[str, Any] = {
            "model": model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "max_completion_tokens": max_tokens,
            "temperature": 0.2,
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        if reasoning is not None:
            # gpt-oss models think before answering, and that counts toward max_completion_tokens.
            # With Groq's default ("medium") the JSON sometimes never came (json_validate_failed).
            body["reasoning_effort"] = reasoning

        attempt = 0
        while True:  # ends by returning a reply or raising; at most max_retries + 1 tries
            try:
                response = await self._client.post("/chat/completions", json=body)
            except httpx.HTTPError as exc:  # timeout, connection refused, ...
                if attempt == self._max_retries:
                    raise LLMBusyError("groq unreachable") from exc
                await asyncio.sleep(min(2.0**attempt, MAX_WAIT_S))
                attempt += 1
                continue
            if response.status_code == 429:
                # Free-tier limit (requests or tokens, per minute or per day: docs/BOARD.md).
                # Fail fast instead of waiting (docs/ANSWERS.md, row 54): the founder gets
                # "busy, try again", quota back. Groq's wait is passed on only to pick the
                # message (a long wait means a daily limit was reached); we never sleep on it.
                retry_after_s = _limit_wait_s(response)
                log.warning("model busy",
                            extra={"status": 429, "model": model, "retry_after_s": retry_after_s})
                raise LLMBusyError("groq 429", retry_after_s=retry_after_s)
            if response.status_code >= 500:
                log.warning("model busy", extra={"status": response.status_code, "model": model})
                if attempt == self._max_retries:
                    raise LLMBusyError(f"groq {response.status_code}")
                await asyncio.sleep(_wait_s(response, attempt))
                attempt += 1
                continue
            if response.status_code != 200:
                code = _error_code(response)
                log.warning("model refused",
                            extra={"status": response.status_code, "model": model, "code": code})
                if code == "json_validate_failed":
                    raise LLMOutputError("the model did not write valid JSON")
                raise LLMError(f"groq {response.status_code} {code}")
            return _read(response, model)

    async def close(self) -> None:
        await self._client.aclose()


def _error_code(response: httpx.Response) -> str:
    """Groq's short error code (for example json_validate_failed), for the log. Only a code made
    of letters and underscores is kept: the error message itself may quote the model's text."""
    try:
        code = response.json()["error"]["code"]
    except (ValueError, KeyError, TypeError):
        return "unknown"
    if isinstance(code, str) and re.fullmatch(r"[a-z_]{1,60}", code):
        return code
    return "unknown"


def _wait_s(response: httpx.Response, attempt: int) -> float:
    try:
        wait = float(response.headers.get("retry-after", 2.0**attempt))
    except ValueError:
        wait = 2.0**attempt
    return min(max(wait, 0.0), MAX_WAIT_S)


def _limit_wait_s(response: httpx.Response) -> float | None:
    """How long Groq asked us to wait after a 429, in seconds, or None when it did not say or
    the header is not a number from 0 to a day (rule 29: the reply is untrusted input)."""
    try:
        wait = float(response.headers["retry-after"])
    except (KeyError, ValueError):
        return None
    if not 0.0 <= wait <= MAX_LIMIT_WAIT_S:  # also refuses "nan" and "inf"
        return None
    return wait


def _read(response: httpx.Response, model: str) -> LLMReply:
    """Pull the text and token counts out of the reply, refusing anything malformed."""
    try:
        data = response.json()
        text = data["choices"][0]["message"]["content"]
        usage = data.get("usage") or {}
        reply = LLMReply(
            text=text if isinstance(text, str) else "",
            model=model,
            input_tokens=int(usage.get("prompt_tokens", 0)),
            output_tokens=int(usage.get("completion_tokens", 0)),
        )
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise LLMError("unreadable reply") from exc
    log.info(
        "model call",
        extra={"model": model, "in": reply.input_tokens, "out": reply.output_tokens},
    )
    return reply
