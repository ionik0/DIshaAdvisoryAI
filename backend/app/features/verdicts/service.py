"""Verdicts: the only entry point other features may call.

The boardroom uses parse() on the Strategist's reply, unverified_numbers() to check it (code
checks now; a judge model comes with paid plans, docs/ANSWERS.md row 52), and save() to store it.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterable, Sequence

from pydantic import ValidationError

from app.core.db import Databases
from app.features.agents.service import AgentResult
from app.features.verdicts import repository
from app.features.verdicts.models import MAX_ANSWER_CHARS, Verdict, VerdictKind
from app.features.verdicts.numbers import unverified

__all__ = [
    "MAX_ANSWER_CHARS",
    "Verdict",
    "VerdictKind",
    "VerdictOutputError",
    "parse",
    "save",
    "unverified_numbers",
]


class VerdictOutputError(Exception):
    """The Strategist's reply was not the required JSON. The text itself is never logged."""


def parse(text: str) -> Verdict:
    """The reply must be exactly one Verdict JSON object (rule 30)."""
    try:
        verdict = Verdict.model_validate(json.loads(text))
    except (ValueError, ValidationError) as exc:
        raise VerdictOutputError("verdict in the wrong format") from exc
    if verdict.verdict is VerdictKind.NOT_VIABLE and verdict.next_steps:
        # "Not viable" is a hard stop: no plan to carry on (docs/BOARD.md).
        verdict = verdict.model_copy(update={"next_steps": []})
    return verdict


def unverified_numbers(verdict: Verdict, sources: Iterable[str]) -> list[str]:
    """Money, percentages and large numbers in the verdict that no source contains."""
    text = "\n".join(
        [verdict.answer, *verdict.conditions, *verdict.next_steps, *verdict.risks,
         *verdict.assumptions, *verdict.pivots, verdict.follow_up or ""]
    )
    return unverified(text, list(sources))


async def save(
    databases: Databases,
    messages_db: str,
    chat_id: str,
    business_id: str,
    message_id: str,
    verdict: Verdict,
    agent_results: Sequence[AgentResult],
) -> str:
    """Store the verdict and the agents' work behind it. Returns the verdict ID."""
    sessions_db = databases.get(messages_db)
    verdict_id = uuid.uuid4().hex
    await repository.add_verdict(
        sessions_db,
        {
            "verdict_id": verdict_id,
            "chat_id": chat_id,
            "business_id": business_id,
            "message_id": message_id,
            "verdict": verdict.verdict.value,
            "body_json": verdict.model_dump_json(),
        },
    )
    if agent_results:
        rows = [
            {
                "output_id": uuid.uuid4().hex,
                "verdict_id": verdict_id,
                "business_id": business_id,
                "agent": result.role.value,
                "model": result.model,
                "output_json": result.model_dump_json(),
                "input_tokens": result.input_tokens,
                "output_tokens": result.output_tokens,
            }
            for result in agent_results
        ]
        await repository.add_agent_outputs(sessions_db, rows)
    return verdict_id
