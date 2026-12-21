"""Read the source register and content files from kb/content/.

    content/sources.toml      the source register: one [[source]] table per source
    content/<collection>/*.md one item per file: a TOML header between +++ lines, then text

TOML is in the standard library (tomllib) and has real dates, so no extra package is needed.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

from app.features.ingestion.models import Item, Source

_FENCE = "+++"


def read_register(path: Path) -> dict[str, Source]:
    """source id -> Source. Duplicate IDs are refused."""
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    register: dict[str, Source] = {}
    for entry in data.get("source", []):
        source = Source(**entry)
        if source.id in register:
            raise ValueError(f"Source {source.id!r} is listed twice in {path.name}.")
        register[source.id] = source
    return register


def read_item(path: Path) -> Item:
    text = path.read_text(encoding="utf-8")
    if not text.startswith(_FENCE + "\n"):
        raise ValueError(f"{path.name}: must start with a +++ header.")
    end = text.find("\n" + _FENCE + "\n", len(_FENCE))
    if end == -1:
        raise ValueError(f"{path.name}: the +++ header is not closed.")
    header = tomllib.loads(text[len(_FENCE) + 1 : end])
    if "key" in header:
        raise ValueError(f"{path.name}: the key comes from the file's place, not the header.")
    key = f"{path.parent.name}/{path.stem}"  # versions are matched by this (ANSWERS 114)
    return Item(**header, key=key, text=text[end + len(_FENCE) + 2 :])


def read_items(folder: Path) -> list[Item]:
    """Every .md file under folder, in name order (so loads are repeatable)."""
    return [read_item(path) for path in sorted(folder.rglob("*.md"))]
