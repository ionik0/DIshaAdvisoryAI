"""Sessions-DB access for verdicts: the verdict and each agent's work behind it.

Every row carries business_id (CLAUDE.md rule 9), and every statement filters by it. Rows are
only added; the one change allowed is the founder's Helpful or Wrong on a verdict.
"""

from __future__ import annotations

from datetime import datetime
from typing import LiteralString

from app.core.ports import Database, Row

_INSERT_VERDICT: LiteralString = (
    "INSERT INTO verdicts (verdict_id, chat_id, business_id, message_id, verdict, body_json, "
    "summary, kb_chunk_ids) VALUES (:verdict_id, :chat_id, :business_id, :message_id, :verdict, "
    ":body_json, :summary, :kb_chunk_ids)"
)

_RECENT_SUMMARIES: LiteralString = (
    "SELECT message_id, summary FROM verdicts "
    "WHERE chat_id = :chat_id AND business_id = :business_id "
    "ORDER BY created_at DESC FETCH FIRST :limit ROWS ONLY"
)

_INSERT_AGENT_OUTPUT: LiteralString = (
    "INSERT INTO agent_outputs (output_id, verdict_id, business_id, agent, model, output_json, "
    "input_tokens, output_tokens) VALUES (:output_id, :verdict_id, :business_id, :agent, :model, "
    ":output_json, :input_tokens, :output_tokens)"
)


async def add_verdict(sessions_db: Database, row: dict[str, object]) -> None:
    await sessions_db.execute(_INSERT_VERDICT, row)


async def recent_summaries(
    sessions_db: Database, chat_id: str, business_id: str, limit: int
) -> list[Row]:
    params = {"chat_id": chat_id, "business_id": business_id}
    return await sessions_db.fetch_all(_RECENT_SUMMARIES, params, limit=limit)


async def add_agent_outputs(sessions_db: Database, rows: list[dict[str, object]]) -> None:
    """All of one session's agent outputs in one round trip (rule 36)."""
    await sessions_db.execute_many(_INSERT_AGENT_OUTPUT, rows)


# --- Make a branch ---------------------------------------------------------------------------

_FOR_BRANCH: LiteralString = (
    "SELECT message_id, verdict, body_json, summary, kb_chunk_ids, created_at FROM verdicts "
    "WHERE chat_id = :chat_id AND business_id = :business_id "
    "ORDER BY created_at DESC FETCH FIRST :limit ROWS ONLY"
)

# Copies start with no Helpful or Wrong: the founder chooses again in the branch.
_INSERT_COPY: LiteralString = (
    "INSERT INTO verdicts (verdict_id, chat_id, business_id, message_id, verdict, body_json, "
    "summary, kb_chunk_ids, created_at) VALUES (:verdict_id, :chat_id, :business_id, :message_id, "
    ":verdict, :body_json, :summary, :kb_chunk_ids, :created_at)"
)


async def for_branch(
    sessions_db: Database, chat_id: str, business_id: str, limit: int
) -> list[Row]:
    params = {"chat_id": chat_id, "business_id": business_id}
    return await sessions_db.fetch_all(_FOR_BRANCH, params, limit=limit)


async def add_copies(sessions_db: Database, rows: list[dict[str, object]]) -> None:
    await sessions_db.execute_many(_INSERT_COPY, rows)


# --- Helpful or Wrong -------------------------------------------------------------------------

_GET_FOR_FEEDBACK: LiteralString = (
    "SELECT verdict_id, message_id, kb_chunk_ids, feedback FROM verdicts "
    "WHERE verdict_id = :verdict_id AND chat_id = :chat_id AND business_id = :business_id"
)

_SET_FEEDBACK: LiteralString = (
    "UPDATE verdicts SET feedback = :feedback, feedback_at = :now "
    "WHERE verdict_id = :verdict_id AND business_id = :business_id"
)


async def get_for_feedback(
    sessions_db: Database, verdict_id: str, chat_id: str, business_id: str
) -> Row | None:
    params = {"verdict_id": verdict_id, "chat_id": chat_id, "business_id": business_id}
    return await sessions_db.fetch_one(_GET_FOR_FEEDBACK, params)


async def set_feedback(
    sessions_db: Database, verdict_id: str, business_id: str, feedback: str, now: datetime
) -> int:
    params = {"verdict_id": verdict_id, "business_id": business_id, "feedback": feedback,
              "now": now}
    return await sessions_db.execute(_SET_FEEDBACK, params)


# --- A session's earlier answers -------------------------------------------------------------

_ANSWERS_OF_CHAT: LiteralString = (
    "SELECT verdict_id, message_id, feedback, body_json, created_at FROM verdicts "
    "WHERE chat_id = :chat_id AND business_id = :business_id "
    "ORDER BY created_at DESC FETCH FIRST :limit ROWS ONLY"
)

# The agents' work behind those answers, in one query (no query per answer, rule 36). Both
# tables are filtered by business_id (rule 9); the join keeps it to this session's answers,
# and :since (the oldest answer returned) keeps it to the answers on this page. Uses the indexes
# ix_verdicts_chat (chat_id, created_at) and ix_agent_outputs_verdict.
_AGENT_WORK_OF_CHAT: LiteralString = (
    "SELECT a.verdict_id, a.agent, a.output_json FROM agent_outputs a "
    "JOIN verdicts v ON v.verdict_id = a.verdict_id "
    "WHERE v.chat_id = :chat_id AND v.business_id = :business_id "
    "AND a.business_id = :business_id AND v.created_at >= :since "
    "ORDER BY a.created_at, a.agent FETCH FIRST :limit ROWS ONLY"
)


async def answers_of_chat(
    sessions_db: Database, chat_id: str, business_id: str, limit: int
) -> list[Row]:
    params = {"chat_id": chat_id, "business_id": business_id}
    return await sessions_db.fetch_all(_ANSWERS_OF_CHAT, params, limit=limit)


async def agent_work_of_chat(
    sessions_db: Database, chat_id: str, business_id: str, since: datetime, limit: int
) -> list[Row]:
    params = {"chat_id": chat_id, "business_id": business_id, "since": since}
    return await sessions_db.fetch_all(_AGENT_WORK_OF_CHAT, params, limit=limit)
