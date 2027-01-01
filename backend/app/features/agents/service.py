"""Agents: the only entry point other features may call.

The boardroom (feature 10) prepares one BoardContext per session with prepare_context() (it
removes personal details once, rule 11), then runs the agents its Strategist picked with
run_agent(), several at the same time. Each agent answers in a strict JSON shape; the numbers it
needs come from the calculators, never from the model (rule 19). Agents never answer the founder.
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import re
import time
from functools import lru_cache
from pathlib import Path

from fastapi import Request
from pydantic import ValidationError

from app.core.ports import LLM, LLMBusyError, LLMOutputError, Redactor
from app.core.security import ApiError
from app.features.agents.config import (
    FINDING_LIST_LIMITS,
    MAX_BACKGROUND_CHARS,
    MAX_BUSINESS_CHARS,
    MAX_INPUT_TOKENS,
    MAX_OUTPUT_TOKENS,
    PROMPT_FILES,
    PROMPTS_DIR,
    SPECIALIST_MODELS,
    SPECIALIST_REASONING,
    STANDARD_MODEL,
)
from app.features.agents.models import (
    AgentFinding,
    AgentResult,
    BoardContext,
    Calculation,
    CalculationRequest,
    Confidence,
)
from app.features.calculators import service as calculators
from app.features.plans.service import AgentRole, Plan
from app.features.sessions.service import MAX_QUESTION_CHARS

__all__ = [
    "STANDARD_MODEL",
    "AgentOutputError",
    "AgentResult",
    "BoardContext",
    "board_message",
    "estimate_tokens",
    "get_llm",
    "get_redactor",
    "model_for",
    "prepare_context",
    "read_prompt",
    "require_supported_language",
    "run_agent",
    "with_background",
]

log = logging.getLogger(__name__)

_HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
_INPUT_PLACEHOLDER = re.compile(r"<[^<>]+>")


def get_llm(request: Request) -> LLM:
    """FastAPI dependency: the model client opened at startup. 503 when none is set up (no
    GROQ_API_KEY in development). Tests replace it with a FakeLLM."""
    llm = request.app.state.llm
    if llm is None:
        raise LLMBusyError("no model API set up here")
    return llm


def get_redactor(request: Request) -> Redactor:
    """FastAPI dependency: the personal-details redactor. Tests replace it with a fake."""
    return request.app.state.redactor


# The KB's own wording for the same rule (kb/app/features/ask/service.py, OTHER_LANGUAGE).
OTHER_LANGUAGE = "Right now only questions in English and Hinglish can be answered."


async def require_supported_language(redactor: Redactor, text: str) -> None:
    """422 when the founder's text is in a language other than English or Hinglish (ANSWERS
    110): its personal details could not be removed, so it must not reach a model. Callers check
    this before taking anything from the founder's quota."""
    if await redactor.other_language(text):
        log.info("question refused: another language")
        raise ApiError(422, "other_language", OTHER_LANGUAGE)


class AgentOutputError(Exception):
    """The model's answer was not the required JSON. The text itself is never logged."""

    def __init__(self, role: AgentRole) -> None:
        super().__init__(f"{role.value} answered in the wrong format")
        self.role = role


def estimate_tokens(text: str) -> int:
    """A safe overestimate: about 4 characters per token, rounded up."""
    return math.ceil(len(text) / 4)


def read_prompt(path: Path) -> str:
    """A prompt file without its HTML comments (the DRAFT note at the top is for people, not
    for the model). Callers keep the result (lru_cache), so each file is read once."""
    return _HTML_COMMENT.sub("", path.read_text(encoding="utf-8")).strip()


@lru_cache
def system_prompt(role: AgentRole) -> str:
    """The shared rules plus the agent's own role, read once (rule 35)."""
    if role not in PROMPT_FILES:
        raise ValueError(f"{role.value} is not an executive agent.")

    calculator_lines = [
        f"   - {name}: {', '.join(inputs)}"
        for name, inputs in calculators.CALCULATOR_INPUTS.items()
    ]
    common = read_prompt(PROMPTS_DIR / "common.md")
    common = common.replace("{calculators}", "\n".join(calculator_lines))
    return f"{common}\n\n{read_prompt(PROMPTS_DIR / PROMPT_FILES[role])}"


async def prepare_context(
    redactor: Redactor, question: str, business: str, background: str
) -> BoardContext:
    """Check the sizes and remove personal details from everything, once per session."""
    if not question.strip() or len(question) > MAX_QUESTION_CHARS:
        raise ValueError(f"The question must be 1 to {MAX_QUESTION_CHARS} characters.")
    if len(business) > MAX_BUSINESS_CHARS:
        raise ValueError(f"The business profile must be at most {MAX_BUSINESS_CHARS} characters.")
    background = background[:MAX_BACKGROUND_CHARS]
    question, business, background = await asyncio.gather(
        redactor.redact(question), redactor.redact(business), redactor.redact(background)
    )
    return BoardContext(question=question, business=business, background=background)


def with_background(context: BoardContext, extra: str) -> BoardContext:
    """The same context with more background in front (for example other agents' findings).
    The extra text comes from model answers built on already-redacted input."""
    background = f"{extra}\n\n{context.background}".strip()
    return BoardContext(question=context.question, business=context.business, background=background)


def board_message(system: str, context: BoardContext) -> str:
    """The question, the business and as much background as fits the input budget (rule 17)."""
    head = (
        f"Founder's question:\n{context.question}\n\n"
        f"Business:\n{context.business or '(no details given)'}\n\n"
        "Background notes:\n"
    )
    spare_tokens = MAX_INPUT_TOKENS - estimate_tokens(system) - estimate_tokens(head)
    if spare_tokens < 0:
        raise ValueError("The question and business profile don't fit the token budget.")
    background = context.background[: spare_tokens * 4] or "(none)"
    return head + background


def model_for(plan: Plan) -> str:
    """The specialists' model on this plan. RuntimeError when none is approved yet."""
    model = SPECIALIST_MODELS.get(plan.models)
    if model is None:
        raise RuntimeError(f"No approved model for the {plan.name} plan yet.")
    return model


async def run_agent(
    llm: LLM, role: AgentRole, plan: Plan, context: BoardContext, *, repair: bool = False,
) -> AgentResult:
    """One executive's analysis. The boardroom has already checked the pick with
    plans.check_board(); this checks again (defence in depth)."""
    if role is AgentRole.STRATEGIST or role not in plan.agents:
        raise ValueError(f"{role.value} is not an executive on the {plan.name} plan.")
    model = model_for(plan)
    system = system_prompt(role)
    if repair:
        system += (
            "\n\nReturn a fresh, short JSON object with the required keys only. "
            "Use plain strings in the arrays. Use empty arrays for anything you do not need."
        )
    user = board_message(system, context)

    started = time.perf_counter()
    try:
        reply = await llm.complete(model, system, user, MAX_OUTPUT_TOKENS, json_mode=True,
                                   reasoning=SPECIALIST_REASONING)
    except LLMOutputError as exc:  # the provider refused the reply as broken JSON
        log.warning("agent answer refused", extra={"role": role.value})
        raise AgentOutputError(role) from exc
    finding = _parse(role, reply.text)
    # Placeholder inputs are requests for more information, not runnable calculations.
    finding.calculations = [
        request for request in finding.calculations
        if not any(
            isinstance(value, str) and _INPUT_PLACEHOLDER.fullmatch(value.strip())
            for value in request.inputs.values()
        )
    ]
    calculations = [_calculate(request) for request in finding.calculations]
    log.info(
        "agent done",
        extra={
            "role": role.value,
            "model": model,
            "in": reply.input_tokens,
            "out": reply.output_tokens,
            "ms": round((time.perf_counter() - started) * 1000),
        },
    )
    return AgentResult(
        role=role,
        model=model,
        finding=finding,
        calculations=calculations,
        input_tokens=reply.input_tokens,
        output_tokens=reply.output_tokens,
    )


def _parse(role: AgentRole, text: str) -> AgentFinding:
    """The model's text must be exactly one AgentFinding JSON object (rule 30)."""
    try:
        return AgentFinding.model_validate(_fit_limits(role, json.loads(text)))
    except (ValueError, ValidationError) as exc:
        log.warning("agent answer refused", extra={"role": role.value})
        raise AgentOutputError(role) from exc


def _fit_limits(role: AgentRole, data: object) -> object:
    """Keep the first items of an over-long list and count a missing confidence as "low".

    The model often writes a point or two too many, and refusing the whole answer for that
    lost the executive. Everything else (extra fields, wrong types, text over its limit) is
    still refused by AgentFinding."""
    if not isinstance(data, dict):
        return data  # AgentFinding refuses it
    fitted: list[str] = []
    for name, limit in FINDING_LIST_LIMITS.items():
        value = data.get(name)
        if isinstance(value, list) and len(value) > limit:
            data[name] = value[:limit]
            fitted.append(name)
    if "confidence" not in data:
        data["confidence"] = Confidence.LOW.value  # unsure, so the Strategist weighs it less
        fitted.append("confidence")
    if fitted:
        # Field names only, never the text (rule 26).
        log.info("agent answer fitted", extra={"role": role.value, "fields": ",".join(fitted)})
    return data


def _calculate(request: CalculationRequest) -> Calculation:
    """Run one requested calculation; a bad request becomes an error note, not a crash."""
    try:
        result = calculators.run_by_name(request.calculator, request.inputs)
    except calculators.UnknownCalculatorError:
        return Calculation(request=request, result=None, error="unknown calculator")
    except ValidationError:
        # Never echo the inputs back: they came from the model.
        return Calculation(request=request, result=None, error="inputs outside the limits")
    return Calculation(request=request, result=result, error=None)
