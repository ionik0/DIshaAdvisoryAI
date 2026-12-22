"""Knowledge settings: how much the KB may add to each agent's input (docs/BOARD.md budget)."""

from __future__ import annotations

TOP_K = 3  # passages per agent: "Knowledge chunks (3 x ~330) | 1,000" tokens in docs/BOARD.md
# The KB already keeps its answer within 1,000 tokens (its rule K9). This is our own cap on the
# text we build from it, at about 4 characters per token, tags and headings included.
MAX_KNOWLEDGE_CHARS = 4400
