"""Personal-detail removal with Microsoft Presidio (rule 11) and the large English spaCy model.

Found details are replaced with a label such as [NAME] or [PHONE]. Indian ID checks (Aadhaar,
PAN, passport, voter ID) are switched on, plus an Indian mobile number pattern. Business facts
(company names, places, dates, amounts) are kept on purpose: the board needs them.

The large model (about 400 MB on disk, about 570 MB of memory) was picked after measuring all
three English models on made-up Indian business text (2026-12-19): it missed the fewest names
and masked the fewest brands, at the same speed. Three cheap rules cover what it gets wrong:
names after a title or cue are removed (_NAME_CUE); a "name" followed by or ending in a
business word ("Om Sai Properties") is kept; and the business's own names (keep) are kept.
It can still miss a name or mask an unfamiliar brand; missing less is preferred.
"""

from __future__ import annotations

import importlib
import re
from collections.abc import Sequence

import tldextract
from presidio_analyzer import AnalyzerEngine, Pattern, PatternRecognizer, RecognizerRegistry
from presidio_analyzer.nlp_engine import NlpEngineProvider
from presidio_analyzer.predefined_recognizers import (
    InAadhaarRecognizer,
    InGstinRecognizer,
    InPanRecognizer,
    InPassportRecognizer,
    InVehicleRegistrationRecognizer,
    InVoterRecognizer,
)

from app.core.ports import DocumentError, PiiRedactor, Redacted

LABELS = {  # what is looked for -> the label left in its place
    "PERSON": "[NAME]",
    "PHONE_NUMBER": "[PHONE]",
    "IN_MOBILE": "[PHONE]",
    "EMAIL_ADDRESS": "[EMAIL]",
    "IN_AADHAAR": "[AADHAAR]",
    "IN_PAN": "[PAN]",
    "IN_PASSPORT": "[PASSPORT]",
    "IN_VOTER": "[VOTER ID]",
    "IN_VEHICLE_REGISTRATION": "[VEHICLE NO]",
    "IN_GSTIN": "[GSTIN]",
    "UPI_ID": "[UPI ID]",
    "IN_IFSC": "[IFSC]",
    "CREDIT_CARD": "[CARD]",
    "IBAN_CODE": "[BANK ACCOUNT]",
    "IP_ADDRESS": "[IP ADDRESS]",
}
_ENTITIES = list(LABELS)  # built once, not per call
MIN_SCORE = 0.4  # Presidio's own confidence; below this, false alarms outnumber real finds
_IN_MOBILE = PatternRecognizer(
    supported_entity="IN_MOBILE",
    patterns=[Pattern("Indian mobile",
                      r"(?<!\d)(?:\+91[\s-]?|0)?[6-9]\d{4}[\s-]?\d{5}(?!\d)", 0.7)],
)
# The same two extra Indian patterns as the backend's redactor, so both hide the same things.
# UPI: handle@bank, not followed by ".letters" (that would be an email address).
_UPI = PatternRecognizer(supported_entity="UPI_ID", patterns=[Pattern(
    "upi_id", r"\b[a-zA-Z0-9.\-_]{2,64}@[a-zA-Z]{2,32}\b(?!\.[a-zA-Z])", 0.85)])
_IFSC = PatternRecognizer(supported_entity="IN_IFSC", patterns=[Pattern(
    "in_ifsc", r"\b[A-Z]{4}0[A-Z0-9]{6}\b", 0.85)])


# The small model misses many Indian names, so a name is also removed when a word in front of it
# says it is one: a title (Mr, Smt, Shri, Dr...) or a phrase such as "My name is" or "Founder:".
# Only capitalised words after the cue are taken (up to 4), so "I am happy" is left alone.
_NAME_CUE = re.compile(
    r"(?:\b(?:Mr|Mrs|Ms|Miss|Dr|Shri|Sri|Smt|Kumari)\.?\s+"
    r"|\b(?:[Mm]y name is|I am|I'm|[Nn]ame\s*[:-]|(?:[Cc]o-?)?[Ff]ounder\s*[:,-]"
    r"|[Pp]roprietor\s*[:,-]|[Oo]wner\s*[:,-]|[Dd]irector\s*[:,-]|[Pp]artner\s*[:,-]"
    r"|[Cc]ontact(?: person)?\s*[:,-]?|[Mm]entor|[Tt]hanks to)\s+"
    r"(?:(?:Mr|Mrs|Ms|Miss|Dr|Shri|Sri|Smt|Kumari)\.?\s+)?)"  # "Contact Mr. X": the name is X
    r"(?P<name>[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,3})"
)

# A "person" found by the model that ends in, or is followed by, one of these words is a business
# ("Sundar Textiles", "Om Sai Properties"), so it is kept. Lower case; checked as whole words.
_BUSINESS_WORDS = frozenset({
    "agencies", "agro", "bakery", "builders", "cafe", "clinic", "co", "dairy", "enterprises",
    "exports", "farms", "foods", "hotel", "industries", "infra", "kitchen", "labs", "limited",
    "llp", "logistics", "ltd", "mart", "motors", "pharma", "pvt", "restaurant", "services",
    "solutions", "stores", "studio", "sweets", "technologies", "textiles", "traders",
    "properties", "ventures",
})
_NEXT_WORD = re.compile(r"\s+([A-Za-z]+)")


def _is_business(text: str, start: int, end: int) -> bool:
    words = text[start:end].split()
    if words and words[-1].lower().strip(".") in _BUSINESS_WORDS:
        return True
    following = _NEXT_WORD.match(text, end)
    return following is not None and following.group(1).lower() in _BUSINESS_WORDS


def _is_kept(name: str, keep: Sequence[str]) -> bool:
    """True when the found words appear, as whole words, inside one of the kept names."""
    wanted = f" {' '.join(name.split()).casefold()} "
    return any(wanted in f" {' '.join(kept.split()).casefold()} " for kept in keep)


# Tables (CSV, DOCX) arrive as "cell | cell" lines, header row first. A column whose title says
# it holds a person's details is hidden whole, because a bare list of names has no sentence
# around it for the model to go on. Titles that name a thing ("Product name") are left alone.
_THING_WORDS = frozenset({
    "bank", "branch", "brand", "business", "category", "city", "company", "course", "crop",
    "district", "file", "firm", "item", "model", "place", "plan", "product", "project", "scheme",
    "service", "shop", "state", "store", "village",
})
_PERSON_WORDS = frozenset({
    "buyer", "client", "customer", "employee", "farmer", "founder", "member", "owner",
    "person", "staff", "student",
})
_PHONE_WORDS = frozenset({"phone", "mobile", "whatsapp", "telephone", "tel", "cell"})


def column_label(title: str) -> str | None:
    """The label that replaces every value in a column with this title, or None to keep it."""
    words = set(re.findall(r"[a-z]+", title.lower()))
    if "email" in re.sub(r"[^a-z]", "", title.lower()):
        return "[EMAIL]"
    if words & _PHONE_WORDS:
        return "[PHONE]"
    if "address" in words:
        return "[ADDRESS]"
    if words & _THING_WORDS:
        return None
    if "contact" in words:
        return "[CONTACT]"
    if "name" in words or "names" in words or (len(words) == 1 and words <= _PERSON_WORDS):
        return "[NAME]"
    return None


def mask_table_columns(text: str) -> Redacted:
    """Hides whole personal-detail columns. A table is a run of lines with at least two cells;
    its first line is the header. Rows with fewer or more cells than the header still have
    each known column hidden by position."""
    lines = text.split("\n")
    removed = 0
    index = 0
    while index < len(lines):
        header = lines[index].split("|")
        index += 1
        if len(header) < 2:
            continue
        # The whole table is passed over here, so a data row is never mistaken for a header.
        labels = [column_label(cell) for cell in header]
        while index < len(lines) and len(cells := lines[index].split("|")) > 1:
            if any(labels):
                cells = [cell.strip() for cell in cells]
                for column, label in enumerate(labels[:len(cells)]):
                    if label and cells[column]:
                        cells[column] = label
                        removed += 1
                lines[index] = " | ".join(cells)
            index += 1
    return Redacted("\n".join(lines), removed)


# Language check. Names are found, and instructions to the AI are caught, only in English and
# Hinglish, so text in another language would slip past both. Each paragraph is scored by how
# many of its words are common words of a language (spaCy's lists; no extra package). Measured
# on made-up text 2026-12-19: English and Hinglish scored 0.16-0.62 on our lists, French, Spanish,
# German and Portuguese 0.04-0.10 on ours and 0.56-0.68 on their own.
UNSUPPORTED_LANGUAGE = ("Right now only English and Hinglish files can be read. Part of this "
                        "file looks like another language.")
_ENGLISH = importlib.import_module("spacy.lang.en.stop_words").STOP_WORDS
_HINGLISH = frozenset({  # common Hindi words typed in English letters
    "hai", "hain", "ho", "hoga", "hogi", "honge", "tha", "thi", "the", "hu", "hoon", "hun", "ka",
    "ki", "ke", "ko", "se", "me", "mein", "mai", "main", "par", "pe", "aur", "ya", "bhi", "nahi",
    "nahin", "na", "mat", "kya", "kyun", "kyon", "kaise", "kab", "kahan", "jo", "jab", "tab",
    "to", "toh", "ye", "yeh", "wo", "woh", "vo", "voh", "is", "us", "in", "un", "iska", "uska",
    "unka", "hamara", "humara", "hamari", "mera", "meri", "mere", "tera", "teri", "tumhara",
    "aapka", "apna", "apni", "apne", "hum", "ham", "tum", "aap", "koi", "kuch", "sab", "bahut",
    "bohot", "zyada", "kam", "accha", "acha", "theek", "thik", "lekin", "magar", "kyunki", "agar",
    "phir", "abhi", "raha", "rahi", "rahe", "karna", "karta", "karte", "karti", "kiya", "kar",
    "liye", "liya", "diya", "dena", "lena", "wala", "wali", "wale", "chahiye", "sakta", "sakte",
    "sakti", "gaya", "gayi", "gaye"
})
_OTHERS = tuple(importlib.import_module(f"spacy.lang.{code}.stop_words").STOP_WORDS
                for code in ("fr", "de", "es", "it", "pt", "nl", "id", "tr", "sv", "pl", "ro",
                             "da", "nb", "fi", "cs"))
_WORD = re.compile(r"[^\W\d_]+")
_LATIN_LETTER = re.compile(r"[A-Za-z\u00c0-\u024f]")
MIN_WORDS = 30  # fewer words than this can't be judged (tables of numbers, short notes)
MIN_LETTERS = 40
OTHER_SHARE = 0.15  # another language must cover this share of words...
LEAD = 1.3  # ...and beat English plus Hinglish by this factor


def looks_like_another_language(text: str) -> bool:
    for paragraph in text.split("\n\n"):
        letters = [char for char in paragraph if char.isalpha()]
        if len(letters) >= MIN_LETTERS:
            latin = sum(bool(_LATIN_LETTER.match(char)) for char in letters)
            if latin / len(letters) < 0.7:  # Devanagari, Arabic, Chinese, Cyrillic...
                return True
        words = [word.lower() for word in _WORD.findall(paragraph)]
        if len(words) < MIN_WORDS:
            continue
        ours = sum(word in _ENGLISH or word in _HINGLISH for word in words) / len(words)
        other = max(sum(word in common for word in words) for common in _OTHERS) / len(words)
        if other >= OTHER_SHARE and other > ours * LEAD:
            return True
    return False


class PresidioRedactor(PiiRedactor):
    def __init__(self) -> None:
        """Loads spaCy and Presidio once (a few seconds): at startup, not per request."""
        # Presidio's email check uses tldextract, which would download the list of domain endings
        # from the internet the first time it sees an email. Use the copy bundled with the
        # package instead, so removing personal details never makes an outbound call (rule 29).
        tldextract.extract = tldextract.TLDExtract(suffix_list_urls=())
        nlp = NlpEngineProvider(nlp_configuration={
            "nlp_engine_name": "spacy",
            "models": [{"lang_code": "en", "model_name": "en_core_web_lg"}],
        }).create_engine()
        registry = RecognizerRegistry(supported_languages=["en"])
        registry.load_predefined_recognizers(languages=["en"], nlp_engine=nlp)
        for recognizer in (InAadhaarRecognizer(), InPanRecognizer(), InPassportRecognizer(),
                           InVoterRecognizer(), InVehicleRegistrationRecognizer(),
                           InGstinRecognizer(), _IN_MOBILE, _UPI, _IFSC):
            registry.add_recognizer(recognizer)
        self._analyzer = AnalyzerEngine(nlp_engine=nlp, registry=registry,
                                        supported_languages=["en"])

    def redact(self, text: str, keep: Sequence[str] = ()) -> Redacted:
        if looks_like_another_language(text):
            raise DocumentError(UNSUPPORTED_LANGUAGE)
        columns = mask_table_columns(text)
        text = columns.text
        found = self._analyzer.analyze(text=text, language="en", entities=_ENTITIES,
                                       score_threshold=MIN_SCORE)
        spans = []
        for item in found:
            label = LABELS[item.entity_type]
            if label == "[NAME]" and (_is_business(text, item.start, item.end)
                                      or _is_kept(text[item.start:item.end], keep)):
                continue  # only names can be kept; phones, emails and IDs are always removed
            spans.append((item.start, item.end, label))
        spans.extend((match.start("name"), match.end("name"), "[NAME]")
                     for match in _NAME_CUE.finditer(text)
                     if not _is_kept(match.group("name"), keep))
        result = replace_spans(text, spans)
        return Redacted(result.text, result.removed + columns.removed)


def replace_spans(text: str, spans: list[tuple[int, int, str]]) -> Redacted:
    """Replace each span with its label. Overlapping finds (a number seen as two kinds) are
    merged first, so no text is cut twice; the earliest, longest span wins."""
    merged: list[tuple[int, int, str]] = []
    for start, end, label in sorted(spans, key=lambda s: (s[0], -s[1])):
        if merged and start < merged[-1][1]:
            last = merged[-1]
            merged[-1] = (last[0], max(last[1], end), last[2])
        else:
            merged.append((start, end, label))
    pieces, position = [], 0
    for start, end, label in merged:
        pieces += [text[position:start], label]
        position = end
    pieces.append(text[position:])
    return Redacted("".join(pieces), len(merged))
