"""Memory: the only entry point other features may call (docs/BOARD.md, "Memory").

Business facts: the Strategist spots facts in a founder's question; they are saved as pending,
and the board only uses them once the founder confirms them (CLAUDE.md). A fact is kept only if
its kind is on the list (row 57) and its value is in the founder's own words, so the model can't
invent one. The founder can also set or correct a fact directly.
Session memory (the rolling window) is the verdict summaries, kept by the verdicts feature.
"""

from __future__ import annotations

import logging
import re
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation

from app.core.db import Databases
from app.core.formatting import group_indian, inr
from app.core.ports import Row
from app.core.security import ApiError
from app.features.businesses import service as businesses
from app.features.memory import repository
from app.features.memory.config import (
    LABELS,
    MAX_FACTS_LISTED,
    MAX_PENDING_PER_BUSINESS,
    MAX_TEXT_CHARS,
    MONEY_KINDS,
    NUMBER_LIMITS,
    FactKind,
)
from app.features.memory.models import FactOut, FactsOut, FactStatus
from app.features.users.service import CurrentUser
from app.features.verdicts.service import NewFact, numbers_in

__all__ = [
    "FactKind",
    "FactOut",
    "FactsOut",
    "add_spotted",
    "context_lines",
    "decide",
    "list_facts",
    "set_fact",
]

log = logging.getLogger(__name__)

_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")
_MONEY_SIGNS = re.compile(r"(₹|rs\.?|inr|/-|,|\s)", re.IGNORECASE)
_KINDS = {kind.value: kind for kind in FactKind}  # lookup by name (rule 34)


def _clean(kind: FactKind, raw: str) -> str | None:
    """The value in its stored form, or None if it breaks the kind's limits."""
    raw = raw.strip()
    if kind not in NUMBER_LIMITS:
        if not raw or len(raw) > MAX_TEXT_CHARS or _CONTROL_CHARS.search(raw):
            return None
        return raw
    most, decimals = NUMBER_LIMITS[kind]
    try:
        value = Decimal(_MONEY_SIGNS.sub("", raw))
    except InvalidOperation:
        return None
    if not value.is_finite() or value < 0 or value > most:
        return None
    if -value.as_tuple().exponent > decimals:  # too many decimal places
        return None
    return format(value.normalize(), "f")


def _show(kind: FactKind, value: str) -> str:
    if kind in MONEY_KINDS:
        return inr(Decimal(value))
    if kind in NUMBER_LIMITS:
        return group_indian(int(Decimal(value)))
    return value


def _out(row: Row) -> FactOut:
    kind = FactKind(row["kind"])
    return FactOut(
        fact_id=row["fact_id"],
        kind=kind,
        label=LABELS[kind],
        value=row["value"],
        status=row["status"],
        created_at=row["created_at"],
    )


def _new_row(business_id: str, kind: FactKind, value: str, status: FactStatus,
             chat_id: str | None, now: datetime) -> dict[str, object]:
    return {
        "fact_id": uuid.uuid4().hex,
        "business_id": business_id,
        "kind": kind.value,
        "value": value,
        "status": status.value,
        "source_chat_id": chat_id,
        "created_at": now,
        "decided_at": now if status is FactStatus.CONFIRMED else None,
    }


# --- for the boardroom ------------------------------------------------------------------------


async def context_lines(databases: Databases, business_id: str) -> str:
    """Confirmed facts as lines for the board's business profile. The caller has already checked
    that the business is the founder's."""
    rows = await repository.list_current(databases.get("alpha"), business_id, MAX_FACTS_LISTED)
    lines = []
    for row in rows:
        if row["status"] == FactStatus.CONFIRMED.value:
            kind = FactKind(row["kind"])
            lines.append(f"{LABELS[kind]}: {_show(kind, row['value'])}")
    return "\n".join(lines)


async def add_spotted(
    databases: Databases,
    business_id: str,
    chat_id: str,
    spotted: Sequence[NewFact],
    question: str,
) -> list[FactOut]:
    """Save facts the Strategist spotted as pending, keeping only those that are on the list,
    within limits, in the founder's own words and new."""
    if not spotted:
        return []
    alpha = databases.get("alpha")
    current = await repository.list_current(alpha, business_id, MAX_FACTS_LISTED)
    known = {(row["kind"], row["value"]) for row in current}
    room = MAX_PENDING_PER_BUSINESS - sum(1 for r in current if r["status"] == "pending")
    question_numbers = numbers_in(question)
    now = datetime.now(UTC)

    rows = []
    for fact in spotted:
        kind = _KINDS.get(fact.kind)
        value = _clean(kind, fact.value) if kind else None
        if kind is None or value is None or (kind.value, value) in known:
            continue
        if kind in NUMBER_LIMITS:
            if Decimal(value).normalize() not in question_numbers:
                continue  # the number isn't in the founder's words: the model made it up
        elif value.casefold() not in question.casefold():
            continue
        if len(rows) >= room:
            break
        rows.append(_new_row(business_id, kind, value, FactStatus.PENDING, chat_id, now))
        known.add((kind.value, value))

    if len(rows) != len(spotted):
        log.info("spotted facts kept", extra={"kept": len(rows), "spotted": len(spotted)})
    if rows:
        await repository.add(alpha, rows)
    return [_out(row) for row in rows]


# --- for the founder --------------------------------------------------------------------------


async def list_facts(databases: Databases, user: CurrentUser, business_id: str) -> FactsOut:
    await businesses.get(databases, user, business_id)  # 404 if not theirs
    rows = await repository.list_current(databases.get("alpha"), business_id, MAX_FACTS_LISTED)
    facts = [_out(row) for row in rows]
    return FactsOut(
        confirmed=[f for f in facts if f.status is FactStatus.CONFIRMED],
        pending=[f for f in facts if f.status is FactStatus.PENDING],
    )


async def decide(
    databases: Databases, user: CurrentUser, business_id: str, fact_id: str, confirm: bool
) -> FactOut:
    """Confirm or reject a pending fact. Confirming replaces the kind's older confirmed value."""
    await businesses.get(databases, user, business_id)  # 404 if not theirs
    alpha = databases.get("alpha")
    row = await repository.get_pending(alpha, business_id, fact_id)
    if row is None:
        raise ApiError(404, "not_found", "Fact not found.")
    now = datetime.now(UTC)
    status = FactStatus.CONFIRMED if confirm else FactStatus.REJECTED
    if confirm:
        await repository.replace_confirmed(alpha, business_id, row["kind"], now)
    if not await repository.decide(alpha, business_id, fact_id, status.value, now):
        raise ApiError(404, "not_found", "Fact not found.")  # decided at the same moment
    return _out({**row, "status": status.value})


async def set_fact(
    databases: Databases, user: CurrentUser, business_id: str, kind: FactKind, raw: str
) -> FactOut:
    """The founder sets or corrects a fact: confirmed at once (it is their own input)."""
    await businesses.get(databases, user, business_id)  # 404 if not theirs
    value = _clean(kind, raw)
    if value is None:
        raise ApiError(422, "invalid_value", f"That is not a valid value for {LABELS[kind]}.")
    alpha = databases.get("alpha")
    now = datetime.now(UTC)
    await repository.replace_confirmed(alpha, business_id, kind.value, now)
    row = _new_row(business_id, kind, value, FactStatus.CONFIRMED, None, now)
    await repository.add(alpha, [row])
    return _out(row)
