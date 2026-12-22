"""POST /feedback (a founder's Helpful or Wrong, sent by the backend) and GET
/feedback/summary (counts for Disha's maintenance pages). Signed by the backend (HMAC);
mounted inside the signed router."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request

from app.core.db import get_reader, get_writer
from app.core.engines import ModelsUnavailableError, get_engines
from app.core.ports import ReadDatabase, WriteDatabase
from app.features.feedback import service
from app.features.feedback.models import FeedbackRequest, FeedbackResult, FeedbackSummary

router = APIRouter(prefix="/feedback")


@router.post("")
async def record(body: FeedbackRequest, request: Request,
                 writer: Annotated[WriteDatabase, Depends(get_writer)]) -> FeedbackResult:
    redactor = None
    if body.note is not None:  # the remover is needed only for a note (503 if not loaded)
        redactor = get_engines(request).redactor
        if redactor is None:
            raise ModelsUnavailableError("personal-detail remover not loaded")
    return await service.record(writer, redactor, body)


@router.get("/summary")
async def summary(reader: Annotated[ReadDatabase, Depends(get_reader)]) -> FeedbackSummary:
    return await service.summary(reader)
