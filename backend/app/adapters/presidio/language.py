"""Is a question in English or Hinglish? The same check as the KB's (kb/app/adapters/presidio/
redactor.py, looks_like_another_language), with smaller minimums because chat questions are short.

Names are found, and so removed, only in English text, so a question in another language would
reach the model with its personal details (rule 11). Each paragraph is checked two ways:
1. Its letters: if fewer than 70% are Latin letters, it is in another script (Devanagari, Arabic,
   Chinese, Cyrillic...). Hindi in Devanagari is refused too, like the KB does.
2. Its words: the share that are common words of English or Hinglish, against the share that are
   common words of 15 other languages (spaCy's own word lists: no extra package). Another
   language must cover at least 15% of the words and beat English plus Hinglish by 1.3 times.

The KB judges a paragraph only from 30 words and 40 letters (whole files). A chat question is
often a single line, so here it is from 6 words and 8 letters. Measured on 2026-12-24 with
made-up questions: every English and Hinglish one passed, every French, Spanish, German, Italian,
Indonesian and Devanagari one of 6 words or more was caught (docs/DECISIONS.md).
"""

from __future__ import annotations

import importlib
import re
from functools import lru_cache

MIN_WORDS = 6  # fewer words than this can't be judged ("GST for SaaS?")
MIN_LETTERS = 8
LATIN_SHARE = 0.7
OTHER_SHARE = 0.15  # another language must cover this share of words...
LEAD = 1.3  # ...and beat English plus Hinglish by this factor

# Common Hindi words typed in English letters: the KB's list, kept the same.
_HINGLISH = frozenset({
    "hai", "hain", "ho", "hoga", "hogi", "honge", "tha", "thi", "the", "hu", "hoon", "hun", "ka",
    "ki", "ke", "ko", "se", "me", "mein", "mai", "main", "par", "pe", "aur", "ya", "bhi", "nahi",
    "nahin", "na", "mat", "kya", "kyun", "kyon", "kaise", "kab", "kahan", "jo", "jab", "tab",
    "to", "toh", "ye", "yeh", "wo", "woh", "vo", "voh", "is", "us", "in", "un", "iska", "uska",
    "unka", "hamara", "humara", "hamari", "mera", "meri", "mere", "tera", "teri", "tumhara",
    "aapka", "apna", "apni", "apne", "hum", "ham", "tum", "aap", "koi", "kuch", "sab", "bahut",
    "bohot", "zyada", "kam", "accha", "acha", "theek", "thik", "lekin", "magar", "kyunki", "agar",
    "phir", "abhi", "raha", "rahi", "rahe", "karna", "karta", "karte", "karti", "kiya", "kar",
    "liye", "liya", "diya", "dena", "lena", "wala", "wali", "wale", "chahiye", "sakta", "sakte",
    "sakti", "gaya", "gayi", "gaye",
})
_OTHER_CODES = ("fr", "de", "es", "it", "pt", "nl", "id", "tr", "sv", "pl", "ro", "da", "nb", "fi",
                "cs")
_WORD = re.compile(r"[^\W\d_]+")
_LATIN_LETTER = re.compile(r"[A-Za-z\u00c0-\u024f]")


@lru_cache(maxsize=1)
def _word_lists() -> tuple[frozenset[str], tuple[frozenset[str], ...]]:
    """English plus Hinglish, and the other languages. Loaded once, on first use: importing
    spaCy takes about a second."""
    english = importlib.import_module("spacy.lang.en.stop_words").STOP_WORDS
    others = tuple(
        frozenset(importlib.import_module(f"spacy.lang.{code}.stop_words").STOP_WORDS)
        for code in _OTHER_CODES
    )
    return frozenset(english) | _HINGLISH, others


def looks_like_another_language(text: str) -> bool:
    ours_words, others = _word_lists()
    for paragraph in text.split("\n\n"):
        letters = [char for char in paragraph if char.isalpha()]
        if len(letters) >= MIN_LETTERS:
            latin = sum(bool(_LATIN_LETTER.match(char)) for char in letters)
            if latin / len(letters) < LATIN_SHARE:
                return True
        words = [word.lower() for word in _WORD.findall(paragraph)]
        if len(words) < MIN_WORDS:
            continue
        ours = sum(word in ours_words for word in words) / len(words)
        other = max(sum(word in common for word in words) for common in others) / len(words)
        if other >= OTHER_SHARE and other > ours * LEAD:
            return True
    return False
