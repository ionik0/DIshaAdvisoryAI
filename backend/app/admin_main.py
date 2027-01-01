"""Admin API: the admin dashboard's backend, a separate app from the founders' API (app/main.py),
built from the same code (ANSWERS 79, 122). Only the Disha team on ADMIN_USER_IDS can use it.

It runs as its own process, so it can be given a database login with fewer rights and be kept
off the founders' API address later. It shares the founders' API's protections (security
headers, body limit, request IDs, safe errors) through core/security.install().

Run locally from backend/ (APP_ENV=development turns on the /docs page):
    $env:APP_ENV = "development"
    .\\.venv\\Scripts\\python.exe -m uvicorn app.admin_main:app --reload --port 8010
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, Depends, FastAPI

from app.core.config import Settings, get_settings
from app.core.container import (
    build_account_directory,
    build_counters,
    build_knowledge_base,
    build_payment_gateway,
    build_token_verifier,
    open_databases,
)
from app.core.db import Databases
from app.core.logging import configure_logging
from app.core.security import install as install_security
from app.features.admin.routes import router as admin_router
from app.features.admin.service import require_admin

API_PREFIX = "/api"

log = logging.getLogger(__name__)


def create_admin_app(settings: Settings | None = None) -> FastAPI:
    """Build the admin API. Tests pass their own Settings."""
    settings = settings or get_settings()
    configure_logging(settings.log_level, json_lines=settings.is_production)
    docs = not settings.is_production

    @asynccontextmanager
    async def lifespan(api: FastAPI) -> AsyncIterator[None]:
        """Open the database pools and the Clerk, Razorpay and KB clients at startup; close them
        at shutdown. Razorpay is used only by Check with Razorpay, the KB only by Restore (a
        business's files come back in the KB before our database)."""
        api.state.databases = await open_databases(settings)
        api.state.accounts = build_account_directory(settings)
        api.state.payments = build_payment_gateway(settings)
        api.state.knowledge = build_knowledge_base(settings)
        try:
            yield
        finally:
            await api.state.counters.close()
            await api.state.databases.close()
            if api.state.accounts is not None:
                await api.state.accounts.close()
            if api.state.payments is not None:
                await api.state.payments.close()
            if api.state.knowledge is not None:
                await api.state.knowledge.close()

    api = FastAPI(
        title=f"{settings.app_name} admin",
        docs_url="/docs" if docs else None,
        redoc_url=None,
        openapi_url="/openapi.json" if docs else None,
        lifespan=lifespan,
    )
    api.state.settings = settings
    api.state.counters = build_counters(settings)
    api.state.databases = Databases({})  # none until startup opens them
    api.state.token_verifier = build_token_verifier(settings)
    api.state.accounts = None  # opened at startup
    api.state.payments = None  # opened at startup
    api.state.knowledge = None  # opened at startup

    install_security(api, settings)  # CORS, SecurityMiddleware and error handlers (rule 28)

    # Deny by default: every admin route needs a signed-in person on the admin list.
    protected = APIRouter(dependencies=[Depends(require_admin)])
    protected.include_router(admin_router)
    api.include_router(protected, prefix=API_PREFIX)

    @api.get(f"{API_PREFIX}/health")
    async def health() -> dict[str, str]:
        """Liveness check. Public."""
        return {"status": "ok"}

    if not settings.admin_user_ids:
        log.warning("ADMIN_USER_IDS is empty: nobody can use the admin API")
    return api


app = create_admin_app()
