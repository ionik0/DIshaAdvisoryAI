"""Usage: the only entry point other features may call.

Keeps model spending in check (CLAUDE.md rule 20, docs/BOARD.md "Cost control"):
1. Meter wraps the model client for one session and adds up every call's tokens per model,
   including retries and agents whose answers were refused (those were paid for too).
2. record() saves the session's tokens and cost per model, and adds paid spending to today's
   total. It runs even when the session failed, because the calls were still made.
3. check_budget() runs before a session starts. Sessions on free models always pass. Sessions on
   paid models pass only while today's spending is below DAILY_SPEND_LIMIT_USD (0 by default, so
   paid models stay off until it is set). A model with no price in config.PRICES is refused.

The limit is checked before a session, not during it, so sessions running at the same moment
can go over it by at most their own worst-case cost (bounded by the token budget, rule 17).
Prepaid credit with auto-recharge off at the provider is the hard ceiling behind it.
"""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Iterable
from datetime import UTC, datetime
from decimal import Decimal

from app.core.dates import india_today, next_india_midnight, seconds_until
from app.core.db import Databases, DatabaseUnavailableError
from app.core.ports import LLM, LLMReply, Reasoning
from app.core.security import ApiError
from app.features.usage import repository
from app.features.usage.config import COST_PLACES, PRICES
from app.features.usage.models import ModelPrice, ModelTotals

__all__ = ["Meter", "check_budget", "cost_usd", "price_known", "record"]

log = logging.getLogger(__name__)

_MILLION = Decimal(1_000_000)


class UnknownPriceError(Exception):
    """A model has no price in config.PRICES, so its cost can't be known."""


def price_known(model: str) -> bool:
    return model in PRICES


def _price(model: str) -> ModelPrice:
    price = PRICES.get(model)
    if price is None:
        raise UnknownPriceError(model)
    return price


def cost_usd(model: str, input_tokens: int, output_tokens: int) -> Decimal:
    """The cost of some tokens of one model, in dollars, to a millionth of a dollar."""
    price = _price(model)
    cost = (
        Decimal(input_tokens) * price.input_per_million_usd
        + Decimal(output_tokens) * price.output_per_million_usd
    ) / _MILLION
    return cost.quantize(COST_PLACES)


class Meter(LLM):
    """The model client for one session, counting tokens per model as calls finish.

    Like a decorator in Java: it implements the same LLM interface, passes every call on to the
    real client and notes the token counts from the reply.
    """

    def __init__(self, llm: LLM) -> None:
        self._llm = llm
        self.totals: dict[str, ModelTotals] = {}

    async def complete(
        self, model: str, system: str, user: str, max_tokens: int, json_mode: bool,
        reasoning: Reasoning | None = None,
    ) -> LLMReply:
        started = time.perf_counter()
        try:
            reply = await self._llm.complete(model, system, user, max_tokens, json_mode,
                                             reasoning=reasoning)
        except Exception as exc:
            log.warning("model call failed", extra={"model": model, "category": type(exc).__name__,
                                                     "ms": round((time.perf_counter() - started) * 1000)})
            raise
        log.info("model call completed", extra={
            "model": model, "input_tokens": reply.input_tokens, "output_tokens": reply.output_tokens,
            "ms": round((time.perf_counter() - started) * 1000),
        })
        # Keyed by the model we asked for, which is how config.PRICES names it.
        totals = self.totals.setdefault(model, ModelTotals())
        totals.calls += 1
        totals.input_tokens += reply.input_tokens
        totals.output_tokens += reply.output_tokens
        return reply

    async def close(self) -> None:
        """Nothing to close: the app owns the real client and closes it at shutdown."""


def _unavailable(headers: dict[str, str] | None = None) -> ApiError:
    # One message for every reason, so nothing about our limits or setup leaks (rule 24).
    return ApiError(503, "board_unavailable",
                    "The board is not available right now. Please try again later.", headers)


async def check_budget(
    databases: Databases,
    models: Iterable[str],
    daily_limit_usd: Decimal,
    now: datetime | None = None,
) -> None:
    """Refuse (503) a session whose models can't be paid for today. Free models always pass,
    without a database call."""
    now = now or datetime.now(UTC)
    paid = False
    for model in models:
        if not price_known(model):
            log.error("model has no price", extra={"model": model})
            raise _unavailable()
        if not _price(model).is_free:
            paid = True
    if not paid:
        return
    if daily_limit_usd <= 0:
        log.warning("paid models are switched off (DAILY_SPEND_LIMIT_USD is 0)")
        raise _unavailable()
    spent = await repository.spent_on(databases.get("alpha"), india_today(now))
    if spent >= daily_limit_usd:
        log.warning("daily spend limit reached", extra={"spent_usd": str(spent)})
        raise _unavailable({"Retry-After": str(seconds_until(next_india_midnight(now), now))})


async def record(
    databases: Databases,
    meter: Meter,
    user_id: str,
    business_id: str,
    chat_id: str,
    kind: str,
    now: datetime | None = None,
) -> Decimal:
    """Save what the session used, per model, and return its total cost in dollars.

    Called at the end of a session, also after a failure. It never raises: a lost usage row must
    not hide the founder's answer, so a database problem is logged instead.
    """
    if not meter.totals:
        return Decimal(0)
    now = now or datetime.now(UTC)
    rows: list[dict[str, object]] = []
    total = Decimal(0)
    for model, totals in meter.totals.items():
        try:
            cost: Decimal | None = cost_usd(model, totals.input_tokens, totals.output_tokens)
        except UnknownPriceError:
            cost = None  # can't happen after check_budget(); saved as unknown rather than 0
            log.error("model has no price", extra={"model": model})
        if cost is not None:
            total += cost
        rows.append(
            {
                "usage_id": uuid.uuid4().hex,
                "user_id": user_id,
                "business_id": business_id,
                "chat_id": chat_id,
                "kind": kind,
                "model": model,
                "calls": totals.calls,
                "input_tokens": totals.input_tokens,
                "output_tokens": totals.output_tokens,
                "cost_usd": cost,
                "created_at": now,
            }
        )
    try:
        alpha = databases.get("alpha")
        await repository.add_usage(alpha, rows)
        if total > 0:
            await repository.add_spend(alpha, india_today(now), total)
    except DatabaseUnavailableError:
        log.warning("usage not saved", extra={"cost_usd": str(total)})
        return total
    log.info(
        "usage saved",
        extra={
            "models": len(rows),
            "calls": sum(t.calls for t in meter.totals.values()),
            "tokens": sum(t.input_tokens + t.output_tokens for t in meter.totals.values()),
            "cost_usd": str(total),
        },
    )
    return total
