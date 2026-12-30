"""Fake embedder: deterministic unit vectors from a hash, no model (tests only)."""

from __future__ import annotations

import hashlib
import math
from collections.abc import Sequence

from app.core.ports import EMBEDDING_DIMS, Embedder


class FakeEmbedder(Embedder):
    version = "fake-embedder@1"

    def __init__(self) -> None:
        self.calls = 0

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        self.calls += 1
        return [_vector(text) for text in texts]


def _vector(text: str) -> list[float]:
    seed = hashlib.sha256(text.encode()).digest()
    raw = [seed[i % len(seed)] - 127.5 for i in range(EMBEDDING_DIMS)]
    norm = math.sqrt(sum(x * x for x in raw))
    return [x / norm for x in raw]
