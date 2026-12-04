"""Development-only endpoint to try one agent from Swagger (agents never answer founders).

app/main.py mounts this router only when APP_ENV=development, so it does not exist in
production. It needs sign-in and consent like everything else, and a GROQ_API_KEY.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import Field

from app.core.models import InputModel
from app.core.ports import LLM, Redactor
from app.core.security import ApiError
from app.features.agents import service
from app.features.agents.config import MAX_BUSINESS_CHARS
from app.features.agents.models import AgentResult
from app.features.agents.service import get_llm, get_redactor
from app.features.consent.service import require_consent
from app.features.plans import service as plans
from app.features.plans.service import AgentRole
from app.features.sessions.service import MAX_QUESTION_CHARS
from app.features.users.service import CurrentUser

router = APIRouter(prefix="/dev/agents", tags=["dev: agents"])


class TryAgentInput(InputModel):
    question: str = Field(min_length=1, max_length=MAX_QUESTION_CHARS)
    business: str = Field(default="", max_length=MAX_BUSINESS_CHARS)
    background: str = Field(default="", max_length=4000)


@router.post("/{role}")
async def try_agent(
    role: AgentRole,
    data: TryAgentInput,
    user: Annotated[CurrentUser, Depends(require_consent)],
    llm: Annotated[LLM, Depends(get_llm)],
    redactor: Annotated[Redactor, Depends(get_redactor)],
) -> AgentResult:
    """Run one executive on your question with your plan's model. Development only."""
    plan = plans.current_plan(user.user_id)
    try:
        plans.check_board(plan.id, [role])
    except plans.PlanRuleError as exc:
        raise ApiError(403, "not_in_plan", "This agent is not on your plan.") from exc
    context = await service.prepare_context(redactor, data.question, data.business, data.background)
    try:
        return await service.run_agent(llm, role, plan, context)
    except service.AgentOutputError as exc:
        raise ApiError(502, "agent_output_invalid", "The agent's answer was malformed.") from exc
