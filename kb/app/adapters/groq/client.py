"""Groq adapter for the AnswerModel port (OpenAI-style chat completions over HTTPS, no SDK).

Rule 29: HTTPS only, a timeout on every call, one retry on network errors and 5xx (shared
`send`), no retry on 429 (the free-tier limit: fail fast), and the reply read as untrusted
input. Nothing of the prompt or reply is logged. The backend has its own Groq adapter; the KB is
a separate service and can't import it.
"""

from __future__ import annotations

import httpx
from pydantic import BaseModel, ValidationError

from app.adapters.http import HttpError, send
from app.core.config import Settings
from app.core.ports import AnswerModel, AnswerModelError, ModelReply

URL = "https://api.groq.com/openai/v1/chat/completions"
MODEL = "openai/gpt-oss-20b"
"""The specialists' free model (root CLAUDE.md, Stack)."""
MAX_TEXT = 4000
"""Characters kept from a reply; a longer one is cut and then fails the answer check."""


class _Message(BaseModel):
    content: str | None = None


class _Choice(BaseModel):
    message: _Message


class _Usage(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0


class _Reply(BaseModel):
    choices: list[_Choice]
    usage: _Usage = _Usage()


class GroqAnswerModel(AnswerModel):
    def __init__(
        self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None,
        model: str = MODEL,
    ) -> None:
        """model: another one only for the judge in scripts/eval_ask.py.
        transport is for tests only (httpx.MockTransport); real calls use the network."""
        self._key = settings.groq_api_key
        self._model = model
        self._client = httpx.AsyncClient(timeout=settings.groq_timeout_s, follow_redirects=False,
                                         transport=transport)

    async def answer(self, system: str, user: str, max_tokens: int) -> ModelReply:
        body = {
            "model": self._model,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": user}],
            "max_completion_tokens": max_tokens,
            "temperature": 0.2,
            "reasoning_effort": "low",  # short thinking: fewer tokens of the shared daily limit
            "response_format": {"type": "json_object"},  # the reply is checked as JSON
        }
        headers = {"Authorization": f"Bearer {self._key.get_secret_value()}"}
        try:
            response = await send(self._client, "POST", URL, json=body, headers=headers)
            reply = _Reply.model_validate(response.json())
        except HttpError as exc:
            raise AnswerModelError(str(exc)) from exc
        except (ValueError, ValidationError) as exc:
            raise AnswerModelError("unexpected response shape") from exc
        if not reply.choices:
            raise AnswerModelError("no answer in the response")
        text = (reply.choices[0].message.content or "")[:MAX_TEXT]
        return ModelReply(text=text, model=self._model,
                          input_tokens=max(reply.usage.prompt_tokens, 0),
                          output_tokens=max(reply.usage.completion_tokens, 0))

    async def close(self) -> None:
        await self._client.aclose()
