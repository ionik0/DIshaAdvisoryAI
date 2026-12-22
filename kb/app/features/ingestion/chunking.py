"""Split text into passages of about 330 tokens (3 passages fit the KB's 1,000-token share,
unless all three are of the greatest length).
Each passage starts with its title: in the FAQ the title is the question, so the searches, the
reranker and the agent that reads the passage all need it.

Splits at paragraph breaks first, then at sentence ends, so a passage rarely stops mid-thought.
Words stand in for tokens here (about 1.3 tokens a word in English); the token cap itself is
enforced on the way out (K9).
"""

from __future__ import annotations

import re

MAX_WORDS = 250  # about 330 tokens, without the title

_PARAGRAPHS = re.compile(r"\n\s*\n")
_SENTENCES = re.compile(r"(?<=[.!?])\s+")


def passages(title: str, text: str) -> list[str]:
    """The passages of one page or file as they are stored, embedded, searched and shown."""
    return [f"{title}\n\n{part}" for part in split(text)]


def split(text: str, max_words: int = MAX_WORDS) -> list[str]:
    pieces: list[str] = []
    for paragraph in _PARAGRAPHS.split(text.strip()):
        pieces.extend(_small_pieces(paragraph.strip(), max_words))

    passages: list[str] = []
    current: list[str] = []
    current_words = 0
    for piece in pieces:
        words = len(piece.split())
        if current and current_words + words > max_words:
            passages.append("\n\n".join(current))
            current, current_words = [], 0
        current.append(piece)
        current_words += words
    if current:
        passages.append("\n\n".join(current))
    return passages


def _small_pieces(paragraph: str, max_words: int) -> list[str]:
    """A paragraph as pieces of at most max_words: whole, by sentences, or by words."""
    if not paragraph:
        return []
    if len(paragraph.split()) <= max_words:
        return [paragraph]
    pieces: list[str] = []
    for sentence in _SENTENCES.split(paragraph):
        words = sentence.split()
        pieces.extend(" ".join(words[i : i + max_words]) for i in range(0, len(words), max_words))
    return pieces
