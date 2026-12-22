"""POST /ask. Signed by the backend (HMAC); mounted inside the signed router."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request

from app.core.db import get_reader
from app.core.engines import Engines, ModelsUnavailableError, get_engines
from app.core.models import india_today
from app.core.ports import ReadDatabase
from app.features.ask import service
from app.features.ask.models import AskRequest, AskResponse

router = APIRouter()



@router.post("/ask")
async def ask(
    body: AskRequest,
    request: Request,
    reader: Annotated[ReadDatabase, Depends(get_reader)],
    engines: Annotated[Engines, Depends(get_engines)],
) -> AskResponse:
    if engines.redactor is None:
        raise ModelsUnavailableError("personal-detail remover not loaded")
    state = request.app.state
    return await service.ask(
        reader, engines.embedder, engines.reranker, engines.redactor, state.answer_model,
        state.ask_cap, body, request_id=request.state.request_id,
        today=india_today(), web=state.web,
        candidates=state.settings.rerank_candidates,
        shared=state.shared_searches,
    )
