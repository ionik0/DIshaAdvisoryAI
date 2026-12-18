"""Alpha DB access for usage.

model_usage: one row per session and model (tokens and cost). Every row carries its business_id
(rule 9). daily_spend: one row per day (India time) with the money spent on paid models that
day, across all founders. It holds no client data, so the daily limit is read from one row
instead of adding up client rows.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import LiteralString

from app.core.db import DuplicateRowError
from app.core.ports import Database

_INSERT_USAGE: LiteralString = (
    "INSERT INTO model_usage (usage_id, user_id, business_id, chat_id, kind, model, calls, "
    "input_tokens, output_tokens, cost_usd, created_at) VALUES (:usage_id, :user_id, "
    ":business_id, :chat_id, :kind, :model, :calls, :input_tokens, :output_tokens, :cost_usd, "
    ":created_at)"
)

# Adds to the day's total in one statement, so two sessions ending at the same moment can't
# overwrite each other. The first paid session of a day inserts the row.
_ADD_SPEND: LiteralString = (
    "MERGE INTO daily_spend d "
    "USING (SELECT :spend_day AS spend_day FROM dual) s "
    "ON (d.spend_day = s.spend_day) "
    "WHEN MATCHED THEN UPDATE SET d.cost_usd = d.cost_usd + :cost_usd "
    "WHEN NOT MATCHED THEN INSERT (spend_day, cost_usd) VALUES (s.spend_day, :cost_usd)"
)

_SPENT: LiteralString = "SELECT cost_usd FROM daily_spend WHERE spend_day = :spend_day"


async def add_usage(alpha: Database, rows: list[dict[str, object]]) -> None:
    """All models of one session in one round trip (rule 36)."""
    await alpha.execute_many(_INSERT_USAGE, rows)


async def add_spend(alpha: Database, spend_day: date, cost_usd: Decimal) -> None:
    params = {"spend_day": spend_day, "cost_usd": cost_usd}
    try:
        await alpha.execute(_ADD_SPEND, params)
    except DuplicateRowError:
        # Another session inserted today's row a moment ago; now it exists, so add to it.
        await alpha.execute(_ADD_SPEND, params)


async def spent_on(alpha: Database, spend_day: date) -> Decimal:
    """Money spent on paid models that day; 0 when nothing was spent."""
    row = await alpha.fetch_one(_SPENT, {"spend_day": spend_day})
    if row is None:
        return Decimal(0)
    return Decimal(row["cost_usd"])
