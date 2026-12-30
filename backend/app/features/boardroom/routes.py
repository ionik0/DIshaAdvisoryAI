"""POST /api/sessions/{chat_id}/ask: ask the board. Needs sign-in and consent.

Everything that can be refused is checked before the stream starts, so it gets a normal status
code: the session must be the founder's (404), the question in English or Hinglish (422), a
model API must be set up and today's spending
on paid models must be below the daily limit (503), and the quota must allow one more board
session (429/403). On Pro, once the month's premium sessions are used, the session runs on
standard models instead of being refused (docs/ANSWERS.md, row 143). After that the answer
streams as server-sent events (docs/ANSWERS.md, row 53); problems then arrive as an `error` event.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path
from fastapi.responses import StreamingResponse

from app.core.config import Settings, app_settings
from app.core.counters import get_counters
from app.core.db import Databases, get_databases
from app.core.ports import LLM, Counters, KnowledgeBase, Redactor
from app.core.security import ApiError
from app.features.agents import service as agents
from app.features.agents.service import get_llm, get_redactor
from app.features.billing.service import ActivePlan, active_plan
from app.features.boardroom import service
from app.features.boardroom.models import AskInput
from app.features.consent.service import require_consent
from app.features.knowledge.service import get_knowledge
from app.features.plans import service as plans
from app.features.quotas import service as quotas
from app.features.quotas.service import Kind
from app.features.sessions import service as sessions
from app.features.usage import service as usage
from app.features.users.service import CurrentUser

router = APIRouter(tags=["boardroom"])


@router.post(
    "/sessions/{chat_id}/ask",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {}}}},
)
async def ask(
    chat_id: Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")],
    data: AskInput,
    user: Annotated[CurrentUser, Depends(require_consent)],
    databases: Annotated[Databases, Depends(get_databases)],
    counters: Annotated[Counters, Depends(get_counters)],
    llm: Annotated[LLM, Depends(get_llm)],
    redactor: Annotated[Redactor, Depends(get_redactor)],
    kb: Annotated[KnowledgeBase | None, Depends(get_knowledge)],
    active: Annotated[ActivePlan, Depends(active_plan)],
    settings: Annotated[Settings, Depends(app_settings)],
) -> StreamingResponse:
    """Ask the board one question. Streams `status`, `agent_started`, `agent_done`, then
    `verdict` (or `clarify`, or `error`) as server-sent events."""
    chat = await sessions.get_chat(databases, user, chat_id)
    await agents.require_supported_language(redactor, data.question)  # 422, nothing used
    # The founder's plan decides the board, or the token they chose to spend.
    plan = active.plan
    if data.use_token is not None:
        plan = plans.get_plan(plans.get_token(data.use_token).runs)
    # Paid models only while today's spending is below the limit (usage feature, rule 20).
    try:
        models = service.models_for(plan)
    except service.BoardFailedError as exc:
        raise ApiError(503, "board_unavailable",
                       "The board is not available right now. Please try again later.") from exc
    await usage.check_budget(databases, models, settings.daily_spend_limit_usd)
    reservation = await quotas.reserve(
        databases,
        counters,
        user,
        active,
        Kind.BOARD_SESSION,
        settings.fair_use_sessions_per_day,
        token=data.use_token,
    )
    if reservation.standard:
        # Pro with its premium sessions for the month used: the same board on standard models.
        plan = plans.on_standard_models(plan)
        try:
            await usage.check_budget(databases, service.models_for(plan),
                                     settings.daily_spend_limit_usd)
        except service.BoardFailedError as exc:
            await quotas.refund(databases, counters, reservation)  # nothing may stay taken
            raise ApiError(503, "board_unavailable",
                           "The board is not available right now. Please try again later.") from exc
        except Exception:
            await quotas.refund(databases, counters, reservation)  # nothing may stay taken
            raise
    board = service.Board(databases=databases, counters=counters, llm=llm, redactor=redactor,
                          knowledge=kb)
    return StreamingResponse(
        service.run(board, user, chat, data.question, reservation, plan),
        media_type="text/event-stream",
        headers={"X-Accel-Buffering": "no"},  # proxies must pass events on at once
    )
