"""The answer check: code, not a model, decides whether an /ask answer may be shown.

The model returns JSON points, each with the tag of its source; code puts the tag on every
sentence (tagged), then this check passes only when every sentence carries a tag the KB gave, no
tag is made up, and every number and web address in a sentence appears in a source that sentence
cites. Anything else fails, and the founder gets a fixed reply instead.
"""

from __future__ import annotations

import re
from collections.abc import Mapping

from app.core.injection import plain

_TAG = re.compile(r"\[[^\[\]]{1,200}\]")
_REFUSAL = re.compile(r"\b(sorry|apologi[sz]e|can[’']?t help|cannot help|unable to help)\b",
                      re.I)
_DIGIT = re.compile(r"\d|[₹%]")
_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
_TOKEN = re.compile(r"[\w.\-/@:?=&%#~+]+")  # one unbroken piece, so the search stays fast
_HOST_END = re.compile(r"[/?#:]")
_NOT_SITES = frozenset({"js", "pdf", "docx", "csv", "xlsx"})  # "Node.js", "plan.pdf"
_OFFICIAL = re.compile(r"(?:[a-z0-9-]+\.)*(?:gov|nic)\.in(?:/\S*)?")
# A sentence ends at . ! ? followed by space, or at a line break; "Rs. 99" and "e.g. x" don't
# end one, and a tag written just after the full stop still belongs to that sentence.
_ABBREVIATIONS = ("rs.", "e.g.", "i.e.", "vs.", "no.", "mr.", "ms.", "dr.", "approx.", "etc.")
_END = re.compile(r"(?<=[.!?])\s+|\n+")


def numbers(text: str) -> set[str]:
    """Numbers as plain digits: "1,00,000" -> "100000", "12.50" -> "12.5"."""
    found = set()
    for raw in _NUMBER.findall(text):
        value = raw.replace(",", "")
        if "." in value:
            value = value.rstrip("0").rstrip(".")
        found.add(value)
    return found


def links(text: str) -> set[str]:
    """Web and email addresses, with or without https://, in one form: "https://www.X.in/a." ->
    "x.in/a". Any ending counts, not a list of known ones: "name.word" is taken for an address."""
    found = set()
    text = re.sub(r"\.{2,}", " ", plain(text).replace("\u3002", "."))  # "wait...then" is no address
    for token in _TOKEN.findall(text.lower()):
        link = token.split("://", 1)[-1].removeprefix("www.").strip("/.:?&-")
        name, _, ending = _HOST_END.split(link, maxsplit=1)[0].rpartition(".")
        if name and len(ending) > 1 and ending.isalpha() and ending not in _NOT_SITES:
            found.add(link)
    return found


def _known_links(used: set[str], tags: list[str], sources: Mapping[str, str]) -> bool:
    """True when each address is in a cited source, as written there or as its site alone. From a
    web page only government addresses count: the page is a trusted site's, but an address on it
    may lead anywhere (the citation already links the page itself)."""
    if not used:
        return True
    known: set[str] = set()
    for tag in tags:
        found = links(sources[tag])
        known |= {k for k in found if _OFFICIAL.fullmatch(k)} if tag.startswith("[Web:") else found
    return all(link in known or any(k.startswith(f"{link}/") for k in known) for link in used)


def sentences(text: str) -> list[str]:
    parts: list[str] = []
    for piece in _END.split(text.strip()):
        piece = piece.strip()
        if not piece:
            continue
        tags_only = not _TAG.sub("", piece).strip(" .!?")
        if parts and (tags_only or parts[-1].lower().endswith(_ABBREVIATIONS)):
            parts[-1] = f"{parts[-1]} {piece}"
        else:
            parts.append(piece)
    return parts


def tagged(text: str, tag: str) -> str:
    """One draft point as shown: each of its sentences ends with the tag ("Point [tag].").
    Tags the model wrote inside the text are dropped; the code places them."""
    parts = []
    for sentence in sentences(_TAG.sub(" ", text)):
        sentence = " ".join(sentence.split()).rstrip(" .!?")
        if sentence:
            parts.append(f"{sentence} {tag}.")
    return " ".join(parts)


def failure(answer: str, sources: Mapping[str, str]) -> str | None:
    """None if the answer passes; else the reason (logged, never shown). sources: tag -> text."""
    found = sentences(answer)
    if not found:
        return "empty"
    source_numbers = {tag: numbers(text) for tag, text in sources.items()}
    for sentence in found:
        tags = _TAG.findall(sentence)
        if not tags:
            return "sentence without a tag"
        if any(tag not in sources for tag in tags):
            return "unknown tag"
        allowed = set().union(*(source_numbers[tag] for tag in tags))
        if not numbers(_TAG.sub(" ", sentence)) <= allowed:
            return "number not in its source"
        if not _known_links(links(_TAG.sub(" ", sentence)), tags, sources):
            return "link not in its source"
    return None


def general_failure(lines: list[str]) -> str | None:
    """General guidance (no source found) may hold no numbers at all: no rates, amounts,
    percentages or dates can reach the founder without a checked source."""
    if any(_DIGIT.search(line) for line in lines):
        return "number in general guidance"
    if any(_TAG.search(line) for line in lines):
        return "tag in general guidance"
    if any(_REFUSAL.search(line) for line in lines):
        return "refusal in general guidance"
    # A founder may be sent to an official site by name, never to any other address.
    if any(not _OFFICIAL.fullmatch(link) for line in lines for link in links(line)):
        return "link in general guidance"
    return None


def phrases(text: str, words: int = 6) -> set[str]:
    """Every run of `words` words, lower case, without tags and punctuation."""
    found = re.findall(r"[a-z0-9']+", _TAG.sub(" ", text).lower())
    return {" ".join(found[i : i + words]) for i in range(len(found) - words + 1)}


def cited(answer: str, sources: Mapping[str, str]) -> list[str]:
    """The source tags the answer uses, in the order they first appear."""
    return list(dict.fromkeys(tag for tag in _TAG.findall(answer) if tag in sources))
