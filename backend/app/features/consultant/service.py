"""Consultant: the only entry point other features may call.

A founder talks to a human Disha consultant (the Personalised Call page). Choices: docs/ANSWERS.md
rows 113-115.
- Included calls (Starter 1, Growth 1, Pro 2 a month; Free none) are requested here: the founder
  picks a business and may add a note. One call is taken from the plan (quotas, kind "call") and
  saved as a request. Cancelling an open request gives the call back.
- Disha is not emailed (ANSWERS 114); it sees the requests in the admin dashboard's Calls queue
  and reaches the founder through their sign-in email in Clerk (ANSWERS 115). So no phone or
  email is stored with a request. From there Disha marks a request done (the call stays used) or
  cancels it (the call goes back, as when the founder cancels; ANSWERS 129).
- Extra calls are booked and paid on Topmate. Topmate has no API, so the app does not count them;
  it only shows the link and the price.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from uuid import uuid4

from app.core.config import Settings
from app.core.db import Databases
from app.core.ports import Counters, Row
from app.core.security import ApiError
from app.features.billing.service import ActivePlan
from app.features.businesses import service as businesses
from app.features.consultant import repository
from app.features.consultant.config import MAX_LISTED
from app.features.consultant.models import (
    CallRequestInput,
    CallRequestOut,
    CallStatus,
    ConsultantOut,
    ContactOut,
    QueuedCall,
)
from app.features.plans import service as plans
from app.features.quotas import service as quotas
from app.features.quotas.service import Kind, Reservation
from app.features.users.service import CurrentUser

__all__ = [
    "CallStatus",
    "QueuedCall",
    "admin_cancel",
    "admin_mark_done",
    "admin_queue",
    "cancel",
    "consultant_page",
    "count_open",
    "request_call",
    "requests_of",
]

log = logging.getLogger(__name__)

_NO_CALLS = "Your plan has no included calls. You can book an extra call on Topmate."
_USED_UP = "You have used the calls in your plan. You can book an extra call on Topmate."


def _to_out(row: Row) -> CallRequestOut:
    return CallRequestOut(
        request_id=row["request_id"],
        business_id=row["business_id"],
        note=row["note"],
        status=row["status"],
        created_at=row["created_at"],
        closed_at=row["closed_at"],
    )


def _not_found() -> ApiError:
    return ApiError(404, "not_found", "Call request not found.")


async def consultant_page(
    settings: Settings,
    databases: Databases,
    user: CurrentUser,
    active: ActivePlan,
    now: datetime | None = None,
) -> ConsultantOut:
    """Disha's contact details, and the calls the founder's plan has left this period."""
    calls = await quotas.allowance(databases, user, active, Kind.CALL, now)
    catalogue = plans.catalogue()
    contact = ContactOut(
        phone=settings.consultant_phone or None,
        email=settings.consultant_email or None,
        topmate_url=settings.consultant_topmate_url or None,
    )
    return ConsultantOut(
        contact=contact,
        calls_in_plan=calls.limit or 0,
        calls_left=calls.left or 0,
        refills_at=calls.refills_at,
        extra_call_inr=catalogue.extra_call_inr,
        extra_call_promo_inr=catalogue.extra_call_promo_inr,
    )


async def requests_of(
    databases: Databases, user: CurrentUser, business_id: str
) -> list[CallRequestOut]:
    """The business's call requests, newest first (at most 20). 404 if it is not the founder's."""
    await businesses.get(databases, user, business_id)  # 404 if not theirs
    rows = await repository.list_for_business(databases.get("alpha"), business_id, MAX_LISTED)
    return [_to_out(row) for row in rows]


async def request_call(
    databases: Databases,
    counters: Counters,
    user: CurrentUser,
    active: ActivePlan,
    business_id: str,
    data: CallRequestInput,
    now: datetime | None = None,
) -> CallRequestOut:
    """Take one included call from the plan and save the request. 403 on Free, 404 if the
    business is not the founder's, 403 or 429 when the plan's calls are used up."""
    now = now or datetime.now(UTC)
    if active.plan.calls == 0:
        raise ApiError(403, "not_in_plan", _NO_CALLS)
    business = await businesses.get(databases, user, business_id)  # 404 if not theirs
    try:
        # Calls have no daily fair-use limit, so the two fair-use numbers are not used.
        reservation = await quotas.reserve(
            databases, counters, user, active, Kind.CALL, fair_sessions=0, fair_tasks=0, now=now
        )
    except ApiError as err:
        if err.code in ("plan_used_up", "allowance_used"):
            raise ApiError(err.status, err.code, _USED_UP, err.headers) from None
        raise

    note = data.note or None  # a note of spaces only became "", which counts as no note
    row = {
        "request_id": uuid4().hex,
        "business_id": business.business_id,
        "user_id": user.user_id,
        "note": note,
        "period_start": reservation.period_start,
        "created_at": now,
    }
    try:
        await repository.add(databases.get("alpha"), row)
    except BaseException:
        await quotas.refund(databases, counters, reservation)  # nothing may stay taken
        raise
    log.info("call requested", extra={"plan": active.plan.id.value, "with_note": note is not None})
    return CallRequestOut(
        request_id=row["request_id"],
        business_id=business.business_id,
        note=note,
        status="requested",
        created_at=now,
        closed_at=None,
    )


async def cancel(
    databases: Databases,
    counters: Counters,
    user: CurrentUser,
    business_id: str,
    request_id: str,
    now: datetime | None = None,
) -> CallRequestOut:
    """Cancel an open request and give its call back to the plan period it came from. 404 if
    the business or request is not the founder's; 409 if the request is already closed."""
    now = now or datetime.now(UTC)
    await businesses.get(databases, user, business_id)  # 404 if not theirs
    alpha = databases.get("alpha")
    row = await repository.get(alpha, business_id, request_id)
    if row is None:
        raise _not_found()
    # The status changes first, and only from "requested": a second cancel finds nothing to
    # change, so the call is given back once.
    if not await repository.cancel(alpha, business_id, request_id, now):
        raise ApiError(409, "call_closed", "This call request is already closed.")
    taken = Reservation(user_id=row["user_id"], kind=Kind.CALL, period_start=row["period_start"])
    await quotas.refund(databases, counters, taken)
    log.info("call request cancelled")
    return CallRequestOut(
        request_id=row["request_id"],
        business_id=row["business_id"],
        note=row["note"],
        status="cancelled",
        created_at=row["created_at"],
        closed_at=now,
    )


# --- admin Calls queue (admin API only, ANSWERS 129-130) ----------------------------------------


def _queued(row: Row) -> QueuedCall:
    return QueuedCall(
        request_id=row["request_id"],
        business_id=row["business_id"],
        user_id=row["user_id"],
        note=row["note"],
        status=row["status"],
        created_at=row["created_at"],
        closed_at=row["closed_at"],
    )


async def admin_queue(
    databases: Databases, closed: bool, offset: int, limit: int
) -> list[QueuedCall]:
    """Requests across all businesses for the admin Calls queue: open ones oldest first, or
    closed ones most recently closed first. The admin API checks the admin list first."""
    rows = await repository.queue(databases.get("alpha"), closed, offset, limit)
    return [_queued(row) for row in rows]


async def count_open(databases: Databases) -> int:
    """How many requests are waiting for Disha (admin overview)."""
    return await repository.count_open(databases.get("alpha"))


async def admin_mark_done(
    databases: Databases, request_id: str, now: datetime | None = None
) -> QueuedCall:
    """Disha had the call: close the request as done. The call stays used. 404 if there is no
    such request; 409 if it is already closed."""
    now = now or datetime.now(UTC)
    alpha = databases.get("alpha")
    row = await repository.get_by_id(alpha, request_id)
    if row is None:
        raise _not_found()
    if not await repository.mark_done(alpha, row["business_id"], request_id, now):
        raise ApiError(409, "call_closed", "This call request is already closed.")
    log.info("call request done")
    return _queued({**row, "status": "done", "closed_at": now})


async def admin_cancel(
    databases: Databases, request_id: str, now: datetime | None = None
) -> QueuedCall:
    """Disha cancels a request: close it and give the call back to the plan period it came from,
    as when the founder cancels. 404 if there is no such request; 409 if it is already closed."""
    now = now or datetime.now(UTC)
    alpha = databases.get("alpha")
    row = await repository.get_by_id(alpha, request_id)
    if row is None:
        raise _not_found()
    # The status changes first, and only from "requested", so the call is given back once.
    if not await repository.cancel(alpha, row["business_id"], request_id, now):
        raise ApiError(409, "call_closed", "This call request is already closed.")
    if row["user_id"] is not None:  # an account removed meanwhile has no plan to give it back to
        taken = Reservation(user_id=row["user_id"], kind=Kind.CALL,
                            period_start=row["period_start"])
        await quotas.give_back(databases, taken)
    log.info("call request cancelled by Disha")
    return _queued({**row, "status": "cancelled", "closed_at": now})
