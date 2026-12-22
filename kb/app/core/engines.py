"""The two local models, loaded once at startup and shared by every request."""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Request

from app.core.ports import DocumentReader, Embedder, PiiRedactor, Reranker

GATE = 0.1
"""Lowest reranker score a passage (KB or web) may have to be returned. Set from the offline
eval (2026-12-18): 0.1 gave hit@3 0.95 and MRR 0.91; off-topic questions scored at most 0.004."""


class ModelsUnavailableError(Exception):
    """The models are not loaded here. The API answers 503."""


@dataclass(frozen=True)
class Engines:
    embedder: Embedder
    reranker: Reranker
    # For founder uploads; None where they are not loaded (uploads then answer 503).
    redactor: PiiRedactor | None = None
    reader: DocumentReader | None = None


def get_engines(request: Request) -> Engines:
    """FastAPI dependency: the loaded models, or 503."""
    engines: Engines | None = request.app.state.engines
    if engines is None:
        raise ModelsUnavailableError("models not loaded")
    return engines
