"""POST /embed: bge-m3 vectors for the backend (for example its memory feature). Stores nothing.

Signed by the backend (HMAC); mounted inside the signed router. The texts are never logged.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.engines import Engines, get_engines
from app.core.ports import EMBEDDING_DIMS
from app.features.embedding.models import EmbedRequest, EmbedResponse

router = APIRouter()


@router.post("/embed")
async def embed(
    body: EmbedRequest, engines: Annotated[Engines, Depends(get_engines)],
) -> EmbedResponse:
    vectors = await engines.embedder.embed(body.texts)
    return EmbedResponse(vectors=vectors, dims=EMBEDDING_DIMS)
