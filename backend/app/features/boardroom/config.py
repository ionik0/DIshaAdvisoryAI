"""Boardroom settings: the Strategist's model per plan tier and its output limits."""

from __future__ import annotations

from pathlib import Path

from app.core.ports import Reasoning
from app.features.agents.service import STANDARD_MODEL
from app.features.plans.service import ModelTier

# The Strategist's model per plan tier: Groq's free tier for Free, Amazon Bedrock with India-only
# routing for paid plans (docs/ANSWERS.md, row 136; `in.` = India geographic inference profile).
STRATEGIST_MODELS: dict[ModelTier, str] = {
    ModelTier.FREE: "openai/gpt-oss-120b",
    ModelTier.BETTER: "in.anthropic.claude-sonnet-5",  # Starter and Growth
    ModelTier.PREMIUM: "in.anthropic.claude-opus-5",  # Pro
    ModelTier.STANDARD: STANDARD_MODEL,  # Pro after its premium sessions (ANSWERS 143)
}

PLAN_MAX_TOKENS = 400  # the planning answer: a short JSON object with the standalone question
VERDICT_MAX_TOKENS = 1500  # docs/BOARD.md: one verdict

# How much the Strategist thinks before answering. Hidden reasoning counts toward the limits
# above. With Groq's default ("medium") a verdict used 924-1,196 of its 1,500 tokens even with
# short notes, and with a real session's notes it ran out, so Groq refused the cut-off JSON
# twice (json_validate_failed). With "low" it used about 600 (measured 2026-12-23, gpt-oss-120b).
PLAN_REASONING: Reasoning = "low"
VERDICT_REASONING: Reasoning = "low"

HISTORY_MESSAGES = 8  # the last 4 questions and answers of this session
HISTORY_QUESTION_CHARS = 300
HISTORY_ANSWER_CHARS = 600

PROMPTS_DIR = Path(__file__).parent / "prompts"
