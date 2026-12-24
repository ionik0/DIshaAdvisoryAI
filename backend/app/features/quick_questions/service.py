"""Quick questions: the only entry point other features may call.

A quick question is one short question answered by Disha's knowledge base (the kb/ service's
POST /ask), not by the board: the KB searches its passages (then trusted web sites) and one small
model writes 2-5 points, each with its source's tag, which the KB checks before sending.

Each one uses one "quick task" from the founder's plan (quotas; kb/CLAUDE.md, ANSWERS 104). The
quick task is given back when no checked answer came: the KB down, busy or at its shared daily
cap, or its fixed reply. Answers are not stored.
"""

from __future__ import annotations

import logging
import time

from app.core.db import Databases
from app.core.ports import (
    Counters,
    KbAnswer,
    KnowledgeBase,
    KnowledgeBaseBusyError,
    KnowledgeBaseError,
    KnowledgeBaseLimitError,
    Redactor,
)
from app.core.security import ApiError
from app.features.agents import service as agents
from app.features.billing.service import ActivePlan
from app.features.businesses import service as businesses
from app.features.knowledge import service as knowledge
from app.features.quick_questions.models import CitationOut, QuickAnswerOut
from app.features.quotas import service as quotas
from app.features.quotas.service import Kind
from app.features.users.service import CurrentUser

__all__ = ["ask"]

log = logging.getLogger(__name__)


def _unavailable() -> ApiError:
    return ApiError(503, "quick_unavailable",
                    "Quick questions are not available right now. Please try again later.")


async def ask(
    databases: Databases,
    counters: Counters,
    kb: KnowledgeBase | None,
    redactor: Redactor,
    user: CurrentUser,
    active: ActivePlan,
    business_id: str,
    question: str,
    fair_sessions: int,
    fair_tasks: int,
) -> QuickAnswerOut:
    """Answer one quick question about one of the founder's businesses."""
    business = await businesses.get(databases, user, business_id)  # 404 if not theirs
    if kb is None:
        raise _unavailable()
    await agents.require_supported_language(redactor, question)  # 422, no quick task used
    # Personal details are removed here and again by the KB, before any model sees them (rule 11).
    clean_question = await redactor.redact(question)
    reservation = await quotas.reserve(
        databases, counters, user, active, Kind.QUICK_TASK, fair_sessions, fair_tasks
    )
    started = time.perf_counter()
    try:
        answer = await kb.ask(clean_question, business.business_id,
                              knowledge.profile_for(business, active.plan))
    except KnowledgeBaseLimitError as exc:
        await quotas.refund(databases, counters, reservation)
        log.warning("quick question refused: kb daily cap")
        raise ApiError(429, "quick_limit",
                       "Quick questions have reached today's limit. Please try again tomorrow.",
                       ) from exc
    except KnowledgeBaseBusyError as exc:
        await quotas.refund(databases, counters, reservation)
        log.warning("quick question refused: kb busy")
        raise ApiError(503, "quick_busy",
                       "Quick questions are busy. Please try again in a minute.") from exc
    except KnowledgeBaseError as exc:
        await quotas.refund(databases, counters, reservation)
        log.warning("quick question failed: kb error")
        raise _unavailable() from exc
    except BaseException:
        await quotas.refund(databases, counters, reservation)  # nothing may stay taken
        raise
    if answer.kind == "fixed":  # no checked answer: the founder keeps their quick task
        await quotas.refund(databases, counters, reservation)
    # The kind and counts only: never the question or the answer (rule 26).
    log.info("quick question", extra={
        "kind": answer.kind,
        "citations": len(answer.citations),
        "ms": round((time.perf_counter() - started) * 1000),
    })
    return _to_out(answer)


def _to_out(answer: KbAnswer) -> QuickAnswerOut:
    return QuickAnswerOut(
        kind=answer.kind,  # checked again here: only the three kinds are accepted
        answer=answer.answer,
        citations=[CitationOut(label=c.label, name=c.name, url=c.url) for c in answer.citations],
    )
