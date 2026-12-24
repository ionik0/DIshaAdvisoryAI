"""HTTP API.

Run locally from backend/ (APP_ENV=development turns on the /docs page):
    $env:APP_ENV = "development"
    .\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, Depends, FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import Settings, get_settings
from app.core.container import (
    build_counters,
    build_knowledge_base,
    build_llm,
    build_payment_gateway,
    build_redactor,
    build_token_verifier,
    check_counters,
    open_databases,
)
from app.core.db import Databases, DatabaseUnavailableError
from app.core.logging import configure_logging
from app.core.ports import CountersUnavailableError, LLMBusyError, LLMError
from app.core.security import (
    ApiError,
    NotSignedInError,
    SecurityMiddleware,
    api_error,
    not_signed_in,
    service_unavailable,
    validation_error,
)
from app.features.agents.routes import router as dev_agents_router
from app.features.billing.routes import router as billing_router
from app.features.billing.routes import webhook_router
from app.features.boardroom.routes import router as boardroom_router
from app.features.businesses.routes import router as businesses_router
from app.features.calculators.routes import router as calculators_router
from app.features.consent.routes import router as consent_router
from app.features.consultant.routes import router as consultant_router
from app.features.memory.routes import router as memory_router
from app.features.plans.routes import router as plans_router
from app.features.privacy.routes import router as privacy_router
from app.features.quick_questions.routes import router as quick_questions_router
from app.features.quotas.routes import router as quotas_router
from app.features.sessions.routes import router as sessions_router
from app.features.uploads.routes import router as uploads_router
from app.features.users.routes import router as users_router
from app.features.users.service import current_user
from app.features.verdicts.routes import router as verdicts_router

API_PREFIX = "/api"  # Caddy forwards /api/* to this app unchanged

log = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the API. Tests pass their own Settings; the server reads them from the environment."""
    settings = settings or get_settings()
    configure_logging(settings.log_level, json_lines=settings.is_production)
    docs = not settings.is_production

    @asynccontextmanager
    async def lifespan(api: FastAPI) -> AsyncIterator[None]:
        """Open the database pools and the model client and check Redis at startup; close
        them at shutdown."""
        api.state.databases = await open_databases(settings)
        await check_counters(api.state.counters)
        api.state.llm = build_llm(settings)
        api.state.payments = build_payment_gateway(settings)
        api.state.knowledge = build_knowledge_base(settings)
        try:
            yield
        finally:
            await api.state.databases.close()
            await api.state.counters.close()
            if api.state.llm is not None:
                await api.state.llm.close()
            if api.state.payments is not None:
                await api.state.payments.close()
            if api.state.knowledge is not None:
                await api.state.knowledge.close()

    api = FastAPI(
        title=settings.app_name,
        docs_url="/docs" if docs else None,
        redoc_url=None,
        openapi_url="/openapi.json" if docs else None,
        lifespan=lifespan,
    )
    api.state.settings = settings
    api.state.databases = Databases({})  # none until startup opens them
    api.state.token_verifier = build_token_verifier(settings)
    api.state.counters = build_counters(settings)
    api.state.llm = None  # opened at startup
    api.state.payments = None  # opened at startup
    api.state.knowledge = None  # opened at startup
    api.state.redactor = build_redactor()

    # The last middleware added is the outermost, so SecurityMiddleware sees every request first.
    if settings.cors_origins:
        api.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_methods=["GET", "POST"],
            allow_headers=["Authorization", "Content-Type"],
            max_age=600,  # browsers cache the preflight for 10 minutes: fewer round trips
        )
    api.add_middleware(
        SecurityMiddleware,
        max_body_bytes=settings.max_body_bytes,
        production=settings.is_production,
    )
    api.add_exception_handler(RequestValidationError, validation_error)
    api.add_exception_handler(DatabaseUnavailableError, service_unavailable)
    api.add_exception_handler(CountersUnavailableError, service_unavailable)
    api.add_exception_handler(LLMBusyError, service_unavailable)
    api.add_exception_handler(LLMError, service_unavailable)
    api.add_exception_handler(NotSignedInError, not_signed_in)
    api.add_exception_handler(ApiError, api_error)

    # Deny by default (CLAUDE.md rule 23): every router goes inside `protected`, which needs a
    # signed-in user. Only two endpoints are public: the health check, and the payment webhook,
    # which Razorpay calls and which accepts only messages signed with our webhook secret.
    protected = APIRouter(dependencies=[Depends(current_user)])
    protected.include_router(plans_router)
    protected.include_router(calculators_router)
    protected.include_router(users_router)
    protected.include_router(consent_router)
    protected.include_router(businesses_router)
    protected.include_router(sessions_router)
    protected.include_router(quotas_router)
    protected.include_router(boardroom_router)
    protected.include_router(verdicts_router)
    protected.include_router(quick_questions_router)
    protected.include_router(uploads_router)
    protected.include_router(memory_router)
    protected.include_router(privacy_router)
    protected.include_router(billing_router)
    protected.include_router(consultant_router)
    if not settings.is_production:
        protected.include_router(dev_agents_router)  # development only: try one agent
    api.include_router(protected, prefix=API_PREFIX)
    api.include_router(webhook_router, prefix=API_PREFIX)

    @api.get(f"{API_PREFIX}/health")
    async def health() -> dict[str, str]:
        """Liveness check. Public."""
        return {"status": "ok"}

    if not docs:
        log.info("API docs are off. Set APP_ENV=development to turn them on locally.")
    return api


app = create_app()
