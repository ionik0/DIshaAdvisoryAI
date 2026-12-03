"""Sessions-DB access for verdicts: the verdict and each agent's work behind it.

Every row carries business_id (CLAUDE.md rule 9). Rows are only added.
"""

from __future__ import annotations

from typing import LiteralString

from app.core.ports import Database, Row

_INSERT_VERDICT: LiteralString = (
    "INSERT INTO verdicts (verdict_id, chat_id, business_id, message_id, verdict, body_json, "
    "summary) VALUES (:verdict_id, :chat_id, :business_id, :message_id, :verdict, :body_json, "
    ":summary)"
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
