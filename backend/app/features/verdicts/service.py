"""Verdicts: the only entry point other features may call.

The boardroom uses parse() on the Strategist's reply, unverified_numbers() to check it (code
checks now; a judge model comes with paid plans, docs/ANSWERS.md row 52), and save() to store it.

The founder can press Helpful or Wrong under each answer (give_feedback(), docs/ANSWERS.md row
102). The choice is kept on the verdict row; when the answer cited KB passages, it is also sent to
the KB (kb/CLAUDE.md, "Feedback"), with an optional note whose personal details are removed first.
"""

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from decimal import Decimal

from pydantic import ValidationError

from app.core.db import Databases
from app.core.ports import KbFigure, KnowledgeBase, KnowledgeBaseError, Redactor
from app.core.security import ApiError
from app.features.agents.service import AgentResult
from app.features.sessions.service import ChatRef
from app.features.verdicts import repository
from app.features.verdicts.models import (
    MAX_ANSWER_CHARS,
    AnswerFeedbackOut,
    FeedbackChoice,
    FeedbackInput,
    FeedbackOut,
    NewFact,
    Verdict,
    VerdictKind,
)
from app.features.verdicts.numbers import TaggedFigure, all_numbers, tag_stem, unverified

__all__ = [
    "MAX_ANSWER_CHARS",
    "AnswerFeedbackOut",
    "FeedbackInput",
    "FeedbackOut",
    "NewFact",
    "Verdict",
    "VerdictKind",
    "VerdictOutputError",
    "all_text",
    "feedback_of_chat",
    "give_feedback",
    "numbers_in",
    "parse",
    "recent_summaries",
    "save",
    "unverified_numbers",
]


log = logging.getLogger(__name__)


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


def unverified_numbers(
    verdict: Verdict,
    sources: Iterable[str],
    figures: Iterable[KbFigure] = (),
    tags: Iterable[str] = (),
) -> list[str]:
    """Money, percentages and large numbers in the verdict that no source contains. A KB
    benchmark figure from this session passes only with its source tag next to it. `tags` are
    the labels of the KB passages of this session: the dates in them are not checked."""
    text = all_text(verdict)
    figures = list(figures)
    labels = [*tags, *(figure.label for figure in figures)]
    return unverified(text, list(sources), _tagged(figures), [tag_stem(tag) for tag in labels])


def all_text(verdict: Verdict) -> str:
    """Everything the founder reads in the verdict, as one text, one part per line."""
    return "\n".join(
        [verdict.answer, *verdict.conditions, *verdict.next_steps, *verdict.risks,
         *verdict.assumptions, *verdict.pivots, verdict.follow_up or "", verdict.summary]
    )


def _tagged(figures: Iterable[KbFigure]) -> list[TaggedFigure]:
    """The figures as exact values with the part of their tag that must be quoted: the type
    and source name. The KB's tag also ends in a date ("[Benchmark figures: Damodaran,
    Jan 2026]"); a tag written with or without that date both count."""
    tagged = []
    for figure in figures:
        try:
            value = Decimal(figure.value).normalize()
        except ArithmeticError:  # not a plain number, or far too large (decimal errors)
            continue  # such a figure can never pass the check
        if not value.is_finite():
            continue
        tagged.append(TaggedFigure(value=value, tag=tag_stem(figure.label),
                                   indicative=figure.indicative))
    return tagged


def numbers_in(text: str) -> set[Decimal]:
    """Every number in a text, as exact values (for memory's "is it in the founder's words")."""
    return all_numbers(text)


async def recent_summaries(databases: Databases, chat: ChatRef, limit: int) -> dict[str, str]:
    """The latest verdict summaries of a chat, by the board message they belong to."""
    rows = await repository.recent_summaries(
        databases.get(chat.messages_db), chat.chat_id, chat.business_id, limit
    )
    return {row["message_id"]: row["summary"] for row in rows if row["summary"]}


async def save(
    databases: Databases,
    messages_db: str,
    chat_id: str,
    business_id: str,
    message_id: str,
    verdict: Verdict,
    agent_results: Sequence[AgentResult],
    kb_chunk_ids: Sequence[str] = (),
) -> str:
    """Store the verdict and the agents' work behind it, with the KB passages it cited (for the
    Helpful and Wrong buttons). Returns the verdict ID."""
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
            "summary": verdict.summary,
            "kb_chunk_ids": ",".join(kb_chunk_ids) or None,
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


# --- Helpful or Wrong -------------------------------------------------------------------------


def _chunk_ids(stored: str | None) -> list[str]:
    """The cited KB passage IDs saved with the verdict (comma-separated; none when empty)."""
    if not stored:
        return []
    return [chunk_id for chunk_id in stored.split(",") if chunk_id]


async def give_feedback(
    databases: Databases,
    chat: ChatRef,
    verdict_id: str,
    data: FeedbackInput,
    *,
    kb: KnowledgeBase | None,
    redactor: Redactor,
    now: datetime | None = None,
) -> FeedbackOut:
    """Save the founder's Helpful or Wrong on one answer of their session (404 if the answer
    isn't in it), and pass it on to the KB when the answer cited KB passages.

    A new click replaces the earlier one. The KB is asked only when something changed (a new
    choice, or a note), so repeated clicks cost nothing. If the KB is not set up or doesn't
    answer, the choice is still saved and the founder sees no error: it is only logged.
    """
    now = now or datetime.now(UTC)
    sessions_db = databases.get(chat.messages_db)
    row = await repository.get_for_feedback(
        sessions_db, verdict_id, chat.chat_id, chat.business_id
    )
    if row is None:
        raise ApiError(404, "not_found", "Answer not found.")
    choice = data.verdict.value
    note = data.note or None  # a note of spaces only was stripped to "": no note
    changed = row["feedback"] != choice
    await repository.set_feedback(sessions_db, verdict_id, chat.business_id, choice, now)

    chunk_ids = _chunk_ids(row["kb_chunk_ids"])
    if kb is not None and chunk_ids and (changed or note is not None):
        clean_note = await redactor.redact(note) if note is not None else None
        try:
            await kb.send_feedback(chat.business_id, chunk_ids, choice, clean_note)
        except KnowledgeBaseError:
            log.warning("answer feedback was saved but not passed to the kb")
    log.info("answer feedback", extra={"feedback": choice, "kb_passages": len(chunk_ids)})
    return FeedbackOut(verdict_id=verdict_id, feedback=FeedbackChoice(choice))


async def feedback_of_chat(
    databases: Databases, chat: ChatRef, limit: int
) -> list[AnswerFeedbackOut]:
    """The newest answers of one session with the founder's choice on each, newest first."""
    rows = await repository.feedback_of_chat(
        databases.get(chat.messages_db), chat.chat_id, chat.business_id, limit
    )
    return [
        AnswerFeedbackOut(
            verdict_id=row["verdict_id"],
            message_id=row["message_id"],
            feedback=FeedbackChoice(row["feedback"]) if row["feedback"] else None,
        )
        for row in rows
    ]
