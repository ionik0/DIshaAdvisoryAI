"""HTTP API.

Run locally from backend/ (APP_ENV=development turns on the /docs page):
    $env:APP_ENV = "development"
    python -m uv run uvicorn app.main:app --reload --port 8000
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import Settings, get_settings
from app.core.container import open_databases
from app.core.db import Databases, DatabaseUnavailableError
from app.core.logging import configure_logging
from app.core.security import SecurityMiddleware, service_unavailable, validation_error
from app.features.calculators.routes import router as calculators_router
from app.features.stages.routes import router as stages_router

API_PREFIX = "/api"  # Caddy forwards /api/* to this app unchanged

log = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the API. Tests pass their own Settings; the server reads them from the environment."""
    settings = settings or get_settings()
    configure_logging(settings.log_level, json_lines=settings.is_production)
    docs = not settings.is_production

    @asynccontextmanager
    async def lifespan(api: FastAPI) -> AsyncIterator[None]:
        """Open the database pools at startup and close them at shutdown."""
        api.state.databases = await open_databases(settings)
        try:
            yield
        finally:
            await api.state.databases.close()

    api = FastAPI(
        title=settings.app_name,
        docs_url="/docs" if docs else None,
        redoc_url=None,
        openapi_url="/openapi.json" if docs else None,
        lifespan=lifespan,
    )
    api.state.databases = Databases({})  # none until startup opens them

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

    # Public for now: these hold no personal data. Routers added after the users feature
    # require a signed-in user (CLAUDE.md rule 23).
    api.include_router(stages_router, prefix=API_PREFIX)
    api.include_router(calculators_router, prefix=API_PREFIX)

    @api.get(f"{API_PREFIX}/health")
    async def health() -> dict[str, str]:
        """Liveness check."""
        return {"status": "ok"}

    if not docs:
        log.info("API docs are off. Set APP_ENV=development to turn them on locally.")
    return api


app = create_app()
