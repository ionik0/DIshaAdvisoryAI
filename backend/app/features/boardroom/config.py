"""Boardroom settings: the Strategist's model per plan tier and its output limits."""

from __future__ import annotations

from pathlib import Path

from app.features.plans.service import ModelTier

# Only the Free tier's model is approved so far (paid models need the user's yes, rule 3).
STRATEGIST_MODELS: dict[ModelTier, str] = {
    ModelTier.FREE: "openai/gpt-oss-120b",
}

PLAN_MAX_TOKENS = 400  # the planning answer: a short JSON object with the standalone question
VERDICT_MAX_TOKENS = 1500  # docs/BOARD.md: one verdict

HISTORY_MESSAGES = 8  # the last 4 questions and answers of this session
HISTORY_QUESTION_CHARS = 300
HISTORY_ANSWER_CHARS = 600

PROMPTS_DIR = Path(__file__).parent / "prompts"
