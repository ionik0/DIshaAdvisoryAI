"""POST /retrieve. Signed by the backend (HMAC); mounted inside the signed router."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request

from app.core.db import get_reader
from app.core.engines import Engines, get_engines
from app.core.models import india_today
from app.core.ports import ReadDatabase
from app.features.retrieval import service
from app.features.retrieval.models import RetrieveRequest, RetrieveResponse

router = APIRouter()



@router.post("/retrieve")
async def retrieve(
    body: RetrieveRequest,
    request: Request,
    reader: Annotated[ReadDatabase, Depends(get_reader)],
    engines: Annotated[Engines, Depends(get_engines)],
) -> RetrieveResponse:
    return await service.retrieve(
        reader, engines.embedder, engines.reranker, body,
        request_id=request.state.request_id, today=india_today(),
        web=request.app.state.web, candidates=request.app.state.settings.rerank_candidates,
        shared=request.app.state.shared_searches,
    )
