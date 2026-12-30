"""Agent settings: which model each plan tier uses, and the token budget (CLAUDE.md rule 17)."""

from __future__ import annotations

from pathlib import Path

from app.core.ports import Reasoning
from app.features.plans.service import AgentRole, ModelTier

# Specialist models per plan tier. Free runs on Groq's free tier. Paid plans run on Amazon Bedrock,
# India-only routing (docs/ANSWERS.md, row 136): an `in.` ID is an India geographic inference
# profile (Mumbai and Hyderabad), and the Bedrock adapter refuses any other ID. Only IDs that AWS
# itself shows for India are used.
# Haiku 4.5's India ID is from AWS's Claude Haiku 4.5 model card (checked 2026-12-25).
STANDARD_MODEL = "in.anthropic.claude-haiku-4-5-20251001-v1:0"

SPECIALIST_MODELS: dict[ModelTier, str] = {
    ModelTier.FREE: "openai/gpt-oss-20b",
    ModelTier.BETTER: "in.anthropic.claude-sonnet-5",  # Starter and Growth
    ModelTier.PREMIUM: "in.anthropic.claude-sonnet-5",  # Pro
    ModelTier.STANDARD: STANDARD_MODEL,  # Pro after its premium sessions (ANSWERS 143)
}

# Token budget for one call (docs/BOARD.md): 6,000 in, 1,500 out, 500 spare.
MAX_INPUT_TOKENS = 6000
MAX_OUTPUT_TOKENS = 1500

# How much the specialists' reasoning models think before answering. Their hidden reasoning
# counts toward MAX_OUTPUT_TOKENS. With Groq's default ("medium"), Groq refused 2 answers out of
# 6 as broken JSON (json_validate_failed); with "low" it refused none, at about a third of the
# tokens (measured 2026-12-23, gpt-oss-20b).
SPECIALIST_REASONING: Reasoning = "low"

# The most items an agent's answer may hold in each list (common.md tells the model the same).
# A longer list is cut to this size instead of refusing the whole answer: on 2026-12-23,
# gpt-oss-20b went over these limits in most answers, at every reasoning level.
FINDING_LIST_LIMITS: dict[str, int] = {
    "points": 6,
    "risks": 4,
    "calculations": 4,
    "questions_for_founder": 3,
}

# Limits on what goes into a call, in characters (about 4 characters per token).
MAX_BUSINESS_CHARS = 1600  # about 400 tokens
MAX_BACKGROUND_CHARS = 14_000  # memory and knowledge; trimmed further to fit the budget

PROMPTS_DIR = Path(__file__).parent / "prompts"
PROMPT_FILES: dict[AgentRole, str] = {
    AgentRole.CMO: "cmo.md",
    AgentRole.CFO: "cfo.md",
    AgentRole.FUNDING_FINDER: "funding_finder.md",
    AgentRole.CEO: "ceo.md",
    AgentRole.COO: "coo.md",
    AgentRole.CCO: "cco.md",
}
