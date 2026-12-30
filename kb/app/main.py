"""KB HTTP API, called only by the backend over the private network.

Run locally from kb/ (APP_ENV=development turns on /docs):
    $env:APP_ENV = "development"
    uv run uvicorn app.main:app --reload --port 8100
"""

from __future__ import annotations

import asyncio
import dataclasses
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException

from app.adapters.documents.reader import FileReader
from app.adapters.groq.client import GroqAnswerModel
from app.adapters.onnx.manifest import EMBEDDER, RERANKER
from app.adapters.onnx.runtime import ModelFileError, load_engines
from app.adapters.oracle.database import open_databases
from app.adapters.tavily.client import TavilySearch
from app.core.auth import NotAuthorisedError, ReplayGuard, verify_signature
from app.core.config import Settings, get_settings
from app.core.db import Databases, DatabaseUnavailableError, get_reader, ping
from app.core.engines import Engines, ModelsUnavailableError, get_engines
from app.core.logging import configure_logging
from app.core.ports import AnswerModel, DocumentError, PiiRedactor, ReadDatabase
from app.core.security import (
    SecurityMiddleware,
    bad_document,
    conflict,
    http_error,
    not_authorised,
    not_found,
    service_unavailable,
    too_many,
    validation_error,
)
from app.features.ask.routes import router as ask_router
from app.features.ask.service import AskLimitError, AskUnavailableError, DailyCap
from app.features.documents.routes import router as documents_router
from app.features.documents.service import DocumentExistsError
from app.features.embedding.routes import router as embedding_router
from app.features.feedback.routes import router as feedback_router
from app.features.feedback.service import PassageNotFoundError
from app.features.privacy.routes import router as privacy_router
from app.features.retrieval.routes import router as retrieval_router
from app.features.retrieval.service import SharedWork
from app.features.websearch.service import WebFallback

log = logging.getLogger(__name__)


def create_app(
    settings: Settings | None = None, *, open_db: bool = True, engines: Engines | None = None,
    web: WebFallback | None = None, answer_model: AnswerModel | None = None,
) -> FastAPI:
    """Build the API. Tests pass their own Settings, open_db=False (no database and no models,
    Rule 0) and, where needed, fake engines."""
    settings = settings or get_settings()
    configure_logging(settings.log_level, json_lines=settings.is_production)
    docs = not settings.is_production

    @asynccontextmanager
    async def lifespan(api: FastAPI) -> AsyncIterator[None]:
        if open_db:
            api.state.databases = Databases(*open_databases(settings))
            if api.state.engines is None:
                api.state.engines = await _load_models(settings)
            if api.state.web is None and settings.tavily_api_key.get_secret_value():
                api.state.web = WebFallback(TavilySearch(settings), settings.web_search_daily_cap)
            if api.state.answer_model is None and settings.groq_api_key.get_secret_value():
                api.state.answer_model = GroqAnswerModel(settings)
        try:
            yield
        finally:
            await api.state.databases.close()
            if api.state.web is not None:
                await api.state.web.close()
            if api.state.answer_model is not None:
                await api.state.answer_model.close()

    api = FastAPI(
        title=settings.app_name,
        docs_url="/docs" if docs else None,
        redoc_url=None,
        openapi_url="/openapi.json" if docs else None,
        lifespan=lifespan,
    )
    api.state.settings = settings
    api.state.databases = Databases()  # none until startup opens them
    api.state.engines = engines
    api.state.web = web  # None: no web fallback (no Tavily key)
    api.state.answer_model = answer_model  # None: /ask answers 503 (no Groq key)
    api.state.ask_cap = DailyCap(settings.ask_daily_cap)
    api.state.shared_searches = SharedWork()
    api.state.replay_guard = ReplayGuard(settings.signature_max_age_s)

    api.add_middleware(
        SecurityMiddleware,
        max_body_bytes=settings.max_body_bytes,
        production=settings.is_production,
    )
    api.add_exception_handler(RequestValidationError, validation_error)
    api.add_exception_handler(HTTPException, http_error)
    api.add_exception_handler(NotAuthorisedError, not_authorised)
    api.add_exception_handler(DatabaseUnavailableError, service_unavailable)
    api.add_exception_handler(ModelsUnavailableError, service_unavailable)
    api.add_exception_handler(DocumentError, bad_document)
    api.add_exception_handler(DocumentExistsError, conflict)
    api.add_exception_handler(PassageNotFoundError, not_found)
    api.add_exception_handler(AskLimitError, too_many)
    api.add_exception_handler(AskUnavailableError, service_unavailable)

    # Deny by default: every feature router goes inside `signed`. Only /health is public.
    signed = APIRouter(dependencies=[Depends(verify_signature)])

    @signed.get("/ping")
    async def signed_ping() -> dict[str, str]:
        """Signed check, so the backend can confirm its key and clock are right."""
        return {"status": "ok"}

    @signed.get("/ready", dependencies=[Depends(get_engines)])
    async def ready(reader: Annotated[ReadDatabase, Depends(get_reader)]) -> dict[str, str]:
        """200 only when the models are loaded and the database answers, else 503. Called by the
        watcher (scripts/kb_watch.py)."""
        if not await ping(reader):
            raise DatabaseUnavailableError("read", "no answer")
        return {"status": "ok"}

    signed.include_router(retrieval_router)
    signed.include_router(ask_router)
    signed.include_router(embedding_router)
    signed.include_router(documents_router)
    signed.include_router(privacy_router)
    signed.include_router(feedback_router)
    api.include_router(signed)

    @api.get("/health")
    async def health() -> dict[str, str]:
        """Liveness check. Public; says nothing about the data."""
        return {"status": "ok"}

    return api


def _load_redactor() -> PiiRedactor:
    """Imported here, not at the top of the file: spaCy takes seconds to import. This way the
    import runs in the worker thread next to the model load, and tests and scripts that never
    upload a file don't pay for it."""
    from app.adapters.presidio.redactor import PresidioRedactor

    return PresidioRedactor()


def _load_reader(threads: int) -> FileReader:
    """The file reader with OCR. Imported here for the same reason as above (OpenCV is slow to
    import)."""
    from app.adapters.documents.ocr import RapidPageOcr

    return FileReader(ocr=RapidPageOcr(threads))


async def _load_models(settings: Settings) -> Engines | None:
    """Both models, hash-checked, plus the personal-detail remover and file reader for uploads
    (some seconds, off the event loop). Missing or wrong files stop a production start (fail
    closed); in development /retrieve, /embed and /documents answer 503 instead."""
    try:
        # One after the other: side by side was measured and gained nothing (model loading holds
        # Python's lock), so the simpler order stays.
        engines = await asyncio.to_thread(load_engines, settings)
        redactor = await asyncio.to_thread(_load_redactor)
        reader = await asyncio.to_thread(_load_reader, settings.model_threads)
        log.info("models loaded", extra={"embedder": EMBEDDER.version,
                                         "reranker": RERANKER.version})
        return dataclasses.replace(engines, redactor=redactor, reader=reader)
    except ModelFileError:
        if settings.is_production:
            raise
        log.warning("models not loaded; /retrieve and /embed answer 503", exc_info=True)
        return None


app = create_app()
