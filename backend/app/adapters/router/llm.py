"""One LLM for feature code that sends each call to the right provider.

Why: feature code (agents, boardroom) asks for a model by its ID and should not know which
company serves it. This router is the single entry point, and the model ID decides:

- IDs that start with "in." are Amazon Bedrock India geographic inference profiles (for example
  in.anthropic.claude-sonnet-5). They run the paid plans' models and keep every call inside
  India (Mumbai or Hyderabad), so they go to Bedrock.
- Every other ID is a free model on Groq (the Free plan), so it goes to Groq.

A provider that is not set up (its API key is empty) is None here. A call for it raises
LLMBusyError, so the API answers 503 instead of sending the call somewhere else (fail closed).
Nothing of the prompt or the reply is logged.
"""

from __future__ import annotations

import logging

from app.core.ports import LLM, LLMBusyError, LLMReply, Reasoning

log = logging.getLogger(__name__)

# Bedrock India geographic inference profiles always start with this (user decision: India only).
BEDROCK_PREFIX = "in."


class ModelRouter(LLM):
    def __init__(self, groq: LLM | None, bedrock: LLM | None) -> None:
        # Either one may be None when its key is not set; calls for it then answer 503.
        self._groq = groq
        self._bedrock = bedrock

    async def complete(
        self,
        model: str,
        system: str,
        user: str,
        max_tokens: int,
        json_mode: bool,
        reasoning: Reasoning | None = None,
    ) -> LLMReply:
        if model.startswith(BEDROCK_PREFIX):
            provider = "bedrock"
            client = self._bedrock
        else:
            provider = "groq"
            client = self._groq
        if client is None:
            # Log the provider only, never the prompt (rule 26).
            log.warning("model provider not set up", extra={"provider": provider})
            raise LLMBusyError(f"{provider} is not set up")
        return await client.complete(model, system, user, max_tokens, json_mode, reasoning)

    async def close(self) -> None:
        """Close each provider's HTTP client, skipping the ones that are not set up."""
        if self._groq is not None:
            await self._groq.close()
        if self._bedrock is not None:
            await self._bedrock.close()
