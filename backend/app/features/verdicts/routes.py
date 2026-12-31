"""HTTP endpoints for verdicts: a session's earlier answers, the founder's Helpful or Wrong on a
board answer, and making a branch (a new session) from one.

All need sign-in and consent. The session must be the founder's own (404 otherwise, so IDs
can't be probed), and the answer must belong to that session.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Path, Query

from app.core.config import Settings, app_settings
from app.core.counters import get_counters
from app.core.db import Databases, get_databases
from app.core.ports import Counters, KnowledgeBase, Redactor
from app.features.agents.service import get_redactor
from app.features.consent.service import require_consent
from app.features.knowledge.service import get_knowledge
from app.features.monitoring import service as monitoring
from app.features.sessions import service as sessions
from app.features.sessions.service import SessionOut
from app.features.users.service import CurrentUser
from app.features.verdicts import service
from app.features.verdicts.models import AnswerOut, FeedbackInput, FeedbackOut

router = APIRouter(tags=["verdicts"])

# IDs are 32 lower-case hex characters (uuid4().hex); anything else is a 422.
HexId = Path(pattern=r"^[0-9a-f]{32}$")
Founder = Annotated[CurrentUser, Depends(require_consent)]
Dbs = Annotated[Databases, Depends(get_databases)]


@router.get("/sessions/{chat_id}/verdicts")
async def list_answer_feedback(
    chat_id: Annotated[str, HexId],
    user: Founder,
    databases: Dbs,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[AnswerOut]:
    """The newest answers of your session, newest first, to show them again: each verdict, who
    was on the board, the numbers worked out by code, and your Helpful or Wrong (null: none
    yet)."""
    chat = await sessions.get_chat(databases, user, chat_id)
    return await service.answers_of_chat(databases, chat, limit)


@router.post("/sessions/{chat_id}/verdicts/{verdict_id}/feedback")
async def give_feedback(
    chat_id: Annotated[str, HexId],
    verdict_id: Annotated[str, HexId],
    data: FeedbackInput,
    background: BackgroundTasks,
    counters: Annotated[Counters, Depends(get_counters)],
    user: Founder,
    databases: Dbs,
    kb: Annotated[KnowledgeBase | None, Depends(get_knowledge)],
    redactor: Annotated[Redactor, Depends(get_redactor)],
) -> FeedbackOut:
    """Mark one answer Helpful or Wrong, with an optional note (up to 500 characters). A new
    click replaces the earlier one."""
    chat = await sessions.get_chat(databases, user, chat_id)
    saved = await service.give_feedback(
        databases, chat, verdict_id, data, kb=kb, redactor=redactor
    )
    background.add_task(monitoring.feedback, counters, saved.feedback.value)
    return saved


@router.post("/sessions/{chat_id}/verdicts/{verdict_id}/branch", status_code=201)
async def make_branch(
    chat_id: Annotated[str, HexId],
    verdict_id: Annotated[str, HexId],
    user: Founder,
    databases: Dbs,
    settings: Annotated[Settings, Depends(app_settings)],
) -> SessionOut:
    """Start a new session from one answer: it begins with this session's messages up to and
    including that answer, so you can try another direction. Uses no session from your plan;
    asking in the branch does. 409 if the business has the most sessions allowed."""
    chat = await sessions.get_chat(databases, user, chat_id)
    return await service.branch(databases, user, chat, verdict_id,
                                settings.max_sessions_per_business)
