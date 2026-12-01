"""HTTP API. Run from backend/: ``uv run uvicorn app.main:app --reload --port 8000``."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_settings
from app.core.db import DatabaseRegistry, get_registry
from app.core.logging import configure_logging
from app.features.calculators.routes import router as calculators_router
from app.features.stages.routes import router as stages_router

API_PREFIX = "/api"  # Caddy forwards /api/* to this app unchanged


@asynccontextmanager
async def lifespan(api: FastAPI) -> AsyncIterator[None]:
    """Close every database pool when the app stops."""
    yield
    await get_registry().close_all()


def create_app() -> FastAPI:
    """Build the FastAPI app with every feature router mounted (one line per feature)."""
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_json)
    api = FastAPI(title=settings.app_name, lifespan=lifespan)
    api.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )

    api.include_router(stages_router, prefix=API_PREFIX)
    api.include_router(calculators_router, prefix=API_PREFIX)

    @api.get(f"{API_PREFIX}/health")
    def health() -> dict[str, str]:
        """Liveness check."""
        return {"status": "ok"}

    @api.get(f"{API_PREFIX}/health/db")
    async def health_db(
        registry: Annotated[DatabaseRegistry, Depends(get_registry)],
    ) -> dict[str, str]:
        """``ok``, ``down`` or ``not_configured`` per logical database. Never shows hosts."""
        return await registry.check_all()

    return api


app = create_app()
