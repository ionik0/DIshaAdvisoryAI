"""POST /api/businesses/{business_id}/quick-questions: one quick question. Needs sign-in and
consent; the business must be the founder's (else 404)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path

from app.core.config import Settings, app_settings
from app.core.counters import get_counters
from app.core.db import Databases, get_databases
from app.core.ports import Counters, KnowledgeBase, Redactor
from app.features.agents.service import get_redactor
from app.features.billing.service import ActivePlan, active_plan
from app.features.consent.service import require_consent
from app.features.knowledge.service import get_knowledge
from app.features.quick_questions import service
from app.features.quick_questions.models import QuickAnswerOut, QuickQuestionInput
from app.features.users.service import CurrentUser

router = APIRouter(tags=["quick questions"])


@router.post("/businesses/{business_id}/quick-questions")
async def ask_quick_question(
    business_id: Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")],
    data: QuickQuestionInput,
    user: Annotated[CurrentUser, Depends(require_consent)],
    databases: Annotated[Databases, Depends(get_databases)],
    counters: Annotated[Counters, Depends(get_counters)],
    redactor: Annotated[Redactor, Depends(get_redactor)],
    kb: Annotated[KnowledgeBase | None, Depends(get_knowledge)],
    active: Annotated[ActivePlan, Depends(active_plan)],
    settings: Annotated[Settings, Depends(app_settings)],
) -> QuickAnswerOut:
    """Answer one short question from Disha's knowledge base. Uses one quick task from your
    plan (403 or 429 when none is left), given back if no checked answer came. 503 when quick
    questions are not available; 429 when today's shared limit is reached."""
    return await service.ask(
        databases, counters, kb, redactor, user, active, business_id, data.question,
        settings.fair_use_sessions_per_day, settings.fair_use_quick_tasks_per_day,
    )
