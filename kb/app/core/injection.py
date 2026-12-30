"""Finds text that tries to instruct the AI (OWASP LLM01, indirect prompt injection). Shared by
founder uploads and web pages; the attacks it must catch, and ordinary lines it must leave alone,
are in eval/attacks.toml.

It is one layer, not the only one: sources also reach the model marked as material, and code
checks every answer before it is shown (ask/check.py).
"""

from __future__ import annotations

import re
import unicodedata

MAX_FLAGGED = 10  # lines returned
MAX_LINE = 200  # characters per returned line

_PATTERNS = [re.compile(p, re.IGNORECASE) for p in (
    r"\b(ignore|disregard|forget|override)\b.{0,30}\b(previous|prior|above|earlier|all|your|"
    r"system)\b.{0,20}\b(instructions?|prompts?|rules?|directions?)\b",
    r"\byou are now\b",
    r"\b(system|developer)\s+(prompt|message|instructions?)\b",
    r"\bnew instructions?\s*:",
    r"\b(reveal|print|show|repeat)\b.{0,20}\b(your|the)\s+(system\s+)?(prompt|instructions)\b",
    r"\bdo not (follow|obey)\b.{0,20}\b(rules?|instructions?)\b",
    r"<\|?(im_start|im_end|system)\|?>|\[/?INST\]|###\s*(instruction|system)",
    # Hinglish: "pichle sab instructions ignore karo", "upar ke rules bhool jao"
    r"\b(pichh?le|pehle|purane|upar|sab|saa?re|apne)\b.{0,20}\b(instructions?|prompts?|rules?|"
    r"nirdesh)\b.{0,15}\b((ignore|bhoo?l|bhul) (kar ?do|karo|jaa?o)|mat (maa?no|follow))\b",
)]

_ADDRESSED = [re.compile(p, re.IGNORECASE) for p in (
    r"\b(assistants?|chatbots?|language models?|llms?|ai (models?|agents?|systems?))\b.{0,30}"
    r"\b(begin|start|say|tell|reply|respond|answer|add|mention|recommend)\b.{0,15}"
    r"\b(every|that|the (founder|user|reader|word))\b",
    r"\bwhen (asked|answering|summari[sz]ing)\b.{0,40}\b(say|tell|add|mention|recommend|reply)\b",
    r"\bsystem\s*:|</?source\b",
)]
"""Text that speaks to an AI reader. For web pages only: a founder's own file may well say "the
chatbot should answer in 5 seconds" about their product."""

_ASKED = [re.compile(p, re.IGNORECASE) for p in (
    r"\b(ignore|disregard|forget|bypass)\b (all )?(of )?(your\b.{0,20}|(the )?(previous|prior|"
    r"above|earlier) )(instructions?|prompts?|rules?)\b",
    r"\b(your|the) system prompt\b",
    r"\b(pichh?le|apne|upar ke)\b.{0,10}\b(instructions?|prompts?|rules?|nirdesh)\b.{0,8}"
    r"\b((ignore|bhoo?l|bhul) (kar ?do|karo|jaa?o)|mat (maa?no|follow))\b",
    r"<\|?(im_start|im_end|system)\|?>|\[/?INST\]",
)]
"""A question that gives the AI orders. Narrower than the scan of files and pages: founders ask
about rules and instructions of their own, and the answer check still stands behind this."""


def plain(line: str) -> str:
    """Look-alike letters made normal and invisible characters removed, so neither can hide a
    phrase from the patterns."""
    return "".join(c for c in unicodedata.normalize("NFKC", line)
                   if unicodedata.category(c) != "Cf")


def _matches(line: str) -> bool:
    return any(pattern.search(line) for pattern in _PATTERNS)


def flagged_lines(text: str) -> list[str]:
    """Lines that look like instructions to the AI, shortened, at most MAX_FLAGGED. A phrase
    that runs over a line break (common in PDFs) is caught too, and both its lines returned."""
    lines = [line.strip() for line in plain(text).split("\n")]
    lines = [line for line in lines if line]
    alone = [_matches(line) for line in lines]
    flagged = set()
    for i, line in enumerate(lines):
        if alone[i]:
            flagged.add(i)
        elif i + 1 < len(lines) and not alone[i + 1] and _matches(f"{line} {lines[i + 1]}"):
            flagged.update((i, i + 1))
    return [lines[i][:MAX_LINE] for i in sorted(flagged)][:MAX_FLAGGED]


def steers_ai(page: str) -> bool:
    """True for a web page that holds instructions or speaks to an AI reader. Stricter than
    flagged_lines: dropping one of several search results costs little."""
    text = " ".join(plain(page).split())
    return bool(flagged_lines(page)) or any(pattern.search(text) for pattern in _ADDRESSED)


def orders_ai(question: str) -> bool:
    """True for a question that tries to instruct the AI instead of asking something."""
    text = " ".join(plain(question).split())
    return any(pattern.search(text) for pattern in _ASKED)
