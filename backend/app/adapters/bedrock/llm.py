"""Amazon Bedrock adapter for the LLM port: the Converse API over HTTPS, with httpx.

No SDK: one small client we control (CLAUDE.md rule 29): HTTPS only, a time limit on every call,
a capped number of retries on 5xx and network errors (waiting for `retry-after`, at most 30 s),
no retry on 429 (fail fast, like the Groq adapter), and the reply treated as untrusted input.
Nothing of the prompt or the reply is logged, and neither is AWS's error message (it may quote
the prompt).

India-only guard: the client talks only to the Mumbai (ap-south-1) or Hyderabad (ap-south-2)
endpoint, and only India geographic inference profiles (model IDs that start with "in.") are
allowed, so a request is never routed to a region outside India (CLAUDE.md rule 10).
Auth is an Amazon Bedrock API key sent as a bearer token.
"""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Any
from urllib.parse import quote

import httpx

from app.core.ports import LLM, LLMBusyError, LLMError, LLMOutputError, LLMReply, Reasoning

log = logging.getLogger(__name__)

MAX_WAIT_S = 30.0  # never sleep longer than this between retries

# The only regions we call: Mumbai and Hyderabad (user decision: client data stays in India).
ALLOWED_REGIONS = frozenset({"ap-south-1", "ap-south-2"})

# An India geographic inference profile ID, for example "in.anthropic.claude-sonnet-5".
# Bedrock routes an "in." profile only between Indian regions; "us.", "global." or a bare model
# ID could send the prompt abroad.
_INDIA_MODEL = re.compile(r"in\.[a-z0-9][a-z0-9.\-:]{1,120}")

# Converse has no JSON switch, so json_mode adds this fixed line to the system text.
JSON_ONLY_LINE = "\n\nAnswer with one JSON object only, with no text before or after it."


class BedrockLLM(LLM):
    def __init__(
        self,
        api_key: str,
        region: str,
        timeout_s: float,
        max_retries: int,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        if region not in ALLOWED_REGIONS:
            # Fail closed at startup: a wrong region must never be called, even once.
            raise ValueError("bedrock region must be ap-south-1 or ap-south-2")
        self._max_retries = max_retries
        self._client = client or httpx.AsyncClient(
            base_url=f"https://bedrock-runtime.{region}.amazonaws.com",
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
        if not _INDIA_MODEL.fullmatch(model):
            # Fail closed before any network call: client data must stay in India
            # (CLAUDE.md rule 10), and only an "in." profile keeps Bedrock inside India.
            # The rejected ID itself is not logged: it is not checked, so it could hold anything.
            log.warning("model refused", extra={"code": "india_guard"})
            raise LLMError("bedrock model must be an India inference profile (in.)")

        system_text = system + JSON_ONLY_LINE if json_mode else system
        body: dict[str, Any] = {
            "system": [{"text": system_text}],
            "messages": [{"role": "user", "content": [{"text": user}]}],
            "inferenceConfig": {"maxTokens": max_tokens, "temperature": 0.2},
        }
        # `reasoning` is accepted for the port's signature but not sent: Claude models on
        # Bedrock run without extended thinking unless asked. Check with a live key later.

        # Quote the model ID anyway, so it can only ever be one path segment.
        path = f"/model/{quote(model, safe='')}/converse"

        attempt = 0
        while True:  # ends by returning a reply or raising; at most max_retries + 1 tries
            try:
                response = await self._client.post(path, json=body)
            except httpx.HTTPError as exc:  # timeout, connection refused, ...
                if attempt == self._max_retries:
                    raise LLMBusyError("bedrock unreachable") from exc
                await asyncio.sleep(min(2.0**attempt, MAX_WAIT_S))
                attempt += 1
                continue
            if response.status_code == 429:
                # ThrottlingException: fail fast instead of waiting, as with Groq
                # (docs/ANSWERS.md, row 54): the founder gets "busy, try again", quota back.
                log.warning("model busy", extra={"status": 429, "model": model})
                raise LLMBusyError("bedrock 429")
            if response.status_code >= 500:
                # ServiceUnavailable, InternalServer, ModelNotReady...: worth a short retry.
                log.warning("model busy", extra={"status": response.status_code, "model": model})
                if attempt == self._max_retries:
                    raise LLMBusyError(f"bedrock {response.status_code}")
                await asyncio.sleep(_wait_s(response, attempt))
                attempt += 1
                continue
            if response.status_code != 200:
                error_type = _error_type(response)
                log.warning(
                    "model refused",
                    extra={"status": response.status_code, "model": model, "code": error_type},
                )
                raise LLMError(f"bedrock {response.status_code} {error_type}")
            return _read(response, model, json_mode)

    async def close(self) -> None:
        await self._client.aclose()


def _error_type(response: httpx.Response) -> str:
    """AWS's error type (for example ValidationException), for the log. AWS sends it in the
    x-amzn-ErrorType header, sometimes followed by ":" and a URL; only the part before ":" is
    kept, and only if it is plain letters. The JSON body's message is never read for the log:
    it may quote the prompt."""
    raw = response.headers.get("x-amzn-ErrorType", "")
    error_type = raw.split(":", 1)[0]
    if re.fullmatch(r"[A-Za-z]{1,60}", error_type):
        return error_type
    return "unknown"


def _wait_s(response: httpx.Response, attempt: int) -> float:
    try:
        wait = float(response.headers.get("retry-after", 2.0**attempt))
    except ValueError:
        wait = 2.0**attempt
    return min(max(wait, 0.0), MAX_WAIT_S)


def _read(response: httpx.Response, model: str, json_mode: bool) -> LLMReply:
    """Pull the text and token counts out of the reply, refusing anything malformed."""
    try:
        data = response.json()
        blocks = data["output"]["message"]["content"]
        if not isinstance(blocks, list):
            raise TypeError("content is not a list")
        # A reply can hold several content blocks; keep the text of every block that has one.
        parts: list[str] = [
            block["text"]
            for block in blocks
            if isinstance(block, dict) and isinstance(block.get("text"), str)
        ]
        usage = data.get("usage") or {}
        reply = LLMReply(
            text="".join(parts),
            model=model,
            input_tokens=int(usage.get("inputTokens", 0)),
            output_tokens=int(usage.get("outputTokens", 0)),
        )
        stop_reason = data.get("stopReason")
    except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
        raise LLMError("unreadable reply") from exc
    log.info(
        "model call",
        extra={"model": model, "in": reply.input_tokens, "out": reply.output_tokens},
    )
    if json_mode and stop_reason == "max_tokens":
        # The answer was cut off at max_tokens, so the JSON is incomplete. Callers treat this
        # like broken JSON (an executive is left out, the verdict gets its one retry).
        raise LLMOutputError("the reply was cut off before the JSON ended")
    return reply
