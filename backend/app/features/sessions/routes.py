"""HTTP endpoints for sessions. All need sign-in and consent."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query

from app.core.config import Settings, app_settings
from app.core.db import Databases, get_databases
from app.features.consent.service import require_consent
from app.features.sessions import service
from app.features.sessions.models import SessionInput, SessionOut, SessionWithMessages
from app.features.users.service import CurrentUser

router = APIRouter(tags=["sessions"])

# IDs are 32 lower-case hex characters (uuid4().hex); anything else is a 422.
HexId = Path(pattern=r"^[0-9a-f]{32}$")
Founder = Annotated[CurrentUser, Depends(require_consent)]
Dbs = Annotated[Databases, Depends(get_databases)]


@router.post("/businesses/{business_id}/sessions", status_code=201)
async def start_session(
    business_id: Annotated[str, HexId],
    user: Founder,
    databases: Dbs,
    settings: Annotated[Settings, Depends(app_settings)],
    data: SessionInput | None = None,
) -> SessionOut:
    """Start a session for one of your businesses. The body (a title) is optional."""
    return await service.start(
        databases, user, business_id, data or SessionInput(), settings.max_sessions_per_business
    )


@router.get("/businesses/{business_id}/sessions")
async def list_sessions(
    business_id: Annotated[str, HexId],
    user: Founder,
    databases: Dbs,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[SessionOut]:
    """A business's sessions, most recently active first."""
    return await service.list_for_business(databases, user, business_id, limit)


@router.get("/sessions/{chat_id}")
async def read_session(
    chat_id: Annotated[str, HexId],
    user: Founder,
    databases: Dbs,
    before_seq: Annotated[int, Query(ge=1, le=10**9)] = 10**9,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> SessionWithMessages:
    """A session and its newest messages, oldest first. For older ones, pass the first
    message's `seq` as `before_seq`."""
    return await service.read(databases, user, chat_id, before_seq, limit)
