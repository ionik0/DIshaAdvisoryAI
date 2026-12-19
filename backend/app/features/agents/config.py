"""Agent settings: which model each plan tier uses, and the token budget (CLAUDE.md rule 17)."""

from __future__ import annotations

from pathlib import Path

from app.features.plans.service import AgentRole, ModelTier

# Specialist models per plan tier. Only the Free tier (Groq free) is approved so far; paid models
# for Starter, Growth and Pro need the user's yes first (rule 3, docs/DECISIONS.md open
# question 13).
SPECIALIST_MODELS: dict[ModelTier, str] = {
    ModelTier.FREE: "openai/gpt-oss-20b",
}

# Token budget for one call (docs/BOARD.md): 6,000 in, 1,500 out, 500 spare.
MAX_INPUT_TOKENS = 6000
MAX_OUTPUT_TOKENS = 1500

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
