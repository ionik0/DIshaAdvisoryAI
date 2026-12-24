"""Admin dashboard: the only entry point other code may call (ANSWERS 119-126).

Runs only in the admin API (app/admin_main.py), never in the founders' API. Every request needs a
signed-in Disha team member on the admin list (ADMIN_USER_IDS); anyone else gets 404, so the
endpoints can't be probed. Slice 1 is read-only, apart from the activity log:
- overview: founders in total, new this week, active today; businesses; plans bought.
- founders: newest first or searched by name or email in Clerk (names and emails live only
  there), with each founder's plan, its end date and when they last opened the app.
- one founder: the same, plus autopay, tokens and their last 20 payments, paid or waiting.
- activity: which admin listed, searched or viewed founders, and when (never the search text).
Slice 2 adds "Check with Razorpay" for one of a founder's orders or autopay setups (ANSWERS 124,
127): it only asks Razorpay and records a payment Razorpay confirms, through billing's own code.
It never starts a plan by hand.
Slice 3 adds the Calls queue (ANSWERS 129-130): founders' included-call requests across all
businesses, with Mark done (the call stays used) and Cancel (the call goes back to the plan).
Slice 4 adds the Deletions page (ANSWERS 131): businesses and accounts founders deleted that
are waiting out their 30 days, with Restore through privacy's own restore code (the KB first,
then Alpha). It only brings data back; nothing here removes anything.
Private files and session messages are never shown (kb/CLAUDE.md, ANSWERS 93).
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime
from typing import Annotated
from uuid import uuid4

from fastapi import Depends, Request

from app.core.config import Settings, app_settings
from app.core.db import Databases
from app.core.ports import (
    Account,
    AccountDirectory,
    AccountDirectoryError,
    KnowledgeBase,
    PaymentGateway,
)
from app.core.security import ApiError
from app.features.admin import repository
from app.features.admin.config import MAX_ACTIVITY_SHOWN, PAGE_SIZE
from app.features.admin.models import (
    ActivityOut,
    AdminAction,
    CallRow,
    CallsPage,
    DeletionRow,
    DeletionsPage,
    FounderDetailOut,
    FounderRow,
    FoundersPage,
    OverviewOut,
    RestoreOut,
)
from app.features.billing import service as billing
from app.features.billing.service import FREE, PaymentCheck
from app.features.businesses import service as businesses
from app.features.consultant import service as consultant
from app.features.consultant.service import QueuedCall
from app.features.privacy import service as privacy
from app.features.privacy.service import RestoreResult
from app.features.users import service as users
from app.features.users.service import CurrentUser, current_user

__all__ = [
    "activity",
    "calls_page",
    "cancel_call",
    "check_payment",
    "deletions_page",
    "founder_detail",
    "founders_page",
    "get_accounts",
    "get_accounts_if_any",
    "mark_call_done",
    "overview",
    "require_admin",
    "restore_account",
    "restore_business",
]

log = logging.getLogger(__name__)


async def require_admin(
    user: Annotated[CurrentUser, Depends(current_user)],
    settings: Annotated[Settings, Depends(app_settings)],
) -> CurrentUser:
    """FastAPI dependency: the signed-in person, only if they are on the admin list. Anyone else
    gets 404, as if the admin API weren't there (rule 23)."""
    if user.user_id not in settings.admin_user_ids:  # a list of at most 20 IDs
        log.warning("admin access denied")
        raise ApiError(404, "not_found", "Not found.")
    return user


def get_accounts(request: Request) -> AccountDirectory:
    """FastAPI dependency: Clerk, opened at startup, or 503 without CLERK_SECRET_KEY."""
    accounts: AccountDirectory | None = request.app.state.accounts
    if accounts is None:
        raise ApiError(503, "accounts_unavailable",
                       "Founder names and emails are not available right now.")
    return accounts


def get_accounts_if_any(request: Request) -> AccountDirectory | None:
    """FastAPI dependency: Clerk, or None without CLERK_SECRET_KEY. The Calls queue works without
    it (names and emails are then missing)."""
    accounts: AccountDirectory | None = request.app.state.accounts
    return accounts


async def _record(
    databases: Databases, admin: CurrentUser, action: AdminAction, subject: str | None,
    now: datetime,
) -> None:
    row = {
        "activity_id": uuid4().hex,
        "admin_user_id": admin.user_id,
        "action": action.value,
        "subject_user_id": subject,
        "created_at": now,
    }
    await repository.add(databases.get("alpha"), row)
    log.info("admin action", extra={"action": action.value})


async def overview(databases: Databases, now: datetime | None = None) -> OverviewOut:
    """The numbers at the top of the dashboard, in three queries run at the same time."""
    now = now or datetime.now(UTC)
    counts, business_count, plan_counts, calls_waiting = await asyncio.gather(
        users.counts(databases, now),
        businesses.count_all(databases),
        billing.plan_counts(databases, now),
        consultant.count_open(databases),
    )
    on_paid_plans = sum(count.on_it_now for count in plan_counts)
    return OverviewOut(
        founders=counts,
        businesses=business_count,
        free_now=max(0, counts.founders - on_paid_plans),
        plans=plan_counts,
        calls_waiting=calls_waiting,
    )


async def founders_page(
    databases: Databases,
    accounts: AccountDirectory,
    admin: CurrentUser,
    query: str | None,
    offset: int,
    now: datetime | None = None,
) -> FoundersPage:
    """One page of founders, newest first, or those whose name, email or ID matches `query`.
    One Clerk call and two queries, whatever the page holds (no N+1)."""
    now = now or datetime.now(UTC)
    # One more than a page, to know whether there is a next page.
    found = await accounts.find_accounts(query, PAGE_SIZE + 1, offset)
    page = found[:PAGE_SIZE]
    ids = [account.user_id for account in page]
    records, plans_by_id = await asyncio.gather(
        users.founders_by_id(databases, ids),
        billing.active_plans_for(databases, ids, now),
    )
    rows = []
    for account in page:
        record = records.get(account.user_id)
        active = plans_by_id.get(account.user_id, FREE)
        rows.append(
            FounderRow(
                user_id=account.user_id,
                name=account.name,
                email=account.email,
                signed_up_at=account.signed_up_at,
                joined_at=record.joined_at if record else None,
                last_seen_on=record.last_seen_on if record else None,
                plan=active.plan.id,
                plan_name=active.plan.name,
                plan_ends_at=active.ends_at,
                deleting=record is not None and record.deleted_at is not None,
            )
        )
    action = AdminAction.SEARCHED_FOUNDERS if query else AdminAction.LISTED_FOUNDERS
    await _record(databases, admin, action, None, now)
    return FoundersPage(founders=rows, offset=offset, has_more=len(found) > PAGE_SIZE)


async def founder_detail(
    databases: Databases,
    accounts: AccountDirectory,
    admin: CurrentUser,
    user_id: str,
    now: datetime | None = None,
) -> FounderDetailOut:
    """One founder: account, plan, end date, autopay, tokens and last payments. 404 if neither
    Clerk nor our database knows them. The view is written to the activity log."""
    now = now or datetime.now(UTC)
    found, records, founder_billing, business_count = await asyncio.gather(
        accounts.get_accounts([user_id]),
        users.founders_by_id(databases, [user_id]),
        billing.founder_billing(databases, user_id, now),
        businesses.count_of_owner(databases, user_id),
    )
    account = found[0] if found else None
    record = records.get(user_id)
    if account is None and record is None:
        raise ApiError(404, "not_found", "Founder not found.")
    await _record(databases, admin, AdminAction.VIEWED_FOUNDER, user_id, now)
    return FounderDetailOut(
        user_id=user_id,
        name=account.name if account else None,
        email=account.email if account else None,
        signed_up_at=account.signed_up_at if account else None,
        joined_at=record.joined_at if record else None,
        last_seen_on=record.last_seen_on if record else None,
        deleting=record is not None and record.deleted_at is not None,
        businesses=business_count,
        billing=founder_billing,
    )


async def check_payment(
    databases: Databases,
    gateway: PaymentGateway,
    admin: CurrentUser,
    user_id: str,
    order_id: str,
    now: datetime | None = None,
) -> PaymentCheck:
    """Check with Razorpay: has this founder's order (or autopay setup) been paid? If Razorpay
    confirms a payment that matches the order, billing records it as the webhook would have.
    404 if the order is not this founder's. Each check is written to the activity log."""
    now = now or datetime.now(UTC)
    result = await billing.admin_check_payment(databases, gateway, user_id, order_id, now)
    await _record(databases, admin, AdminAction.CHECKED_PAYMENT, user_id, now)
    log.info("admin payment check", extra={"order_id": order_id, "outcome": result.outcome.value})
    return result


async def _names(
    accounts: AccountDirectory | None, user_ids: list[str], page: str = "call queue"
) -> dict[str, Account] | None:
    """Clerk accounts by user ID, or None when Clerk is not set up or not reachable: the page
    still works, just without names (logged)."""
    if accounts is None:
        return None
    if not user_ids:
        return {}
    try:
        found = await accounts.get_accounts(user_ids)
    except AccountDirectoryError:
        log.warning("%s shown without names: Clerk not reachable", page)
        return None
    return {account.user_id: account for account in found}


async def calls_page(
    databases: Databases, accounts: AccountDirectory | None, closed: bool, offset: int
) -> CallsPage:
    """One page of the Calls queue (open oldest first, or closed most recent first) with each
    founder's name and email from Clerk and the business name. One query for the page, then one
    Clerk call and one query for names, at the same time (no N+1)."""
    queued = await consultant.admin_queue(databases, closed, offset, PAGE_SIZE + 1)
    page = queued[:PAGE_SIZE]
    user_ids = list(dict.fromkeys(call.user_id for call in page if call.user_id is not None))
    accounts_by_id, business_names = await asyncio.gather(
        _names(accounts, user_ids),
        businesses.names_by_id(databases, [call.business_id for call in page]),
    )
    rows = []
    for call in page:
        account = None
        if accounts_by_id is not None and call.user_id is not None:
            account = accounts_by_id.get(call.user_id)
        rows.append(_call_row(call, account, business_names.get(call.business_id)))
    return CallsPage(calls=rows, offset=offset, has_more=len(queued) > PAGE_SIZE,
                     names_shown=accounts_by_id is not None)


def _call_row(call: QueuedCall, account: Account | None, business_name: str | None) -> CallRow:
    return CallRow(
        request_id=call.request_id,
        user_id=call.user_id,
        name=account.name if account else None,
        email=account.email if account else None,
        business_id=call.business_id,
        business_name=business_name,
        note=call.note,
        status=call.status,
        created_at=call.created_at,
        closed_at=call.closed_at,
    )


async def mark_call_done(
    databases: Databases, admin: CurrentUser, request_id: str, now: datetime | None = None
) -> CallRow:
    """The call took place: close the request as done (the call stays used). Logged."""
    now = now or datetime.now(UTC)
    call = await consultant.admin_mark_done(databases, request_id, now)
    await _record(databases, admin, AdminAction.MARKED_CALL_DONE, call.user_id, now)
    return _call_row(call, None, None)


async def cancel_call(
    databases: Databases, admin: CurrentUser, request_id: str, now: datetime | None = None
) -> CallRow:
    """Cancel a request: the call goes back to the founder's plan. Logged."""
    now = now or datetime.now(UTC)
    call = await consultant.admin_cancel(databases, request_id, now)
    await _record(databases, admin, AdminAction.CANCELLED_CALL, call.user_id, now)
    return _call_row(call, None, None)


async def deletions_page(
    databases: Databases, accounts: AccountDirectory | None, accounts_kind: bool, offset: int,
    now: datetime | None = None,
) -> DeletionsPage:
    """One page of deleted accounts (with the businesses deleted with them) or businesses deleted
    on their own, soonest removed first, with names and emails from Clerk. One query, then one
    Clerk call (no N+1)."""
    waiting = await privacy.waiting(databases, accounts_kind, offset, PAGE_SIZE + 1, now)
    page = waiting[:PAGE_SIZE]
    user_ids = list(dict.fromkeys(row.user_id for row in page))
    accounts_by_id = await _names(accounts, user_ids, "deletions page")
    rows = []
    for row in page:
        account = accounts_by_id.get(row.user_id) if accounts_by_id is not None else None
        rows.append(
            DeletionRow(
                kind=row.kind,
                user_id=row.user_id,
                name=account.name if account else None,
                email=account.email if account else None,
                business_id=row.business_id,
                business_name=row.business_name,
                businesses=row.businesses,
                deleted_at=row.deleted_at,
                removed_after=row.removed_after,
                can_restore=row.can_restore,
            )
        )
    return DeletionsPage(deletions=rows, offset=offset, has_more=len(waiting) > PAGE_SIZE,
                         names_shown=accounts_by_id is not None)


async def _after_restore(
    databases: Databases, admin: CurrentUser, action: AdminAction, result: RestoreResult,
    now: datetime,
) -> RestoreOut:
    """Write a restore that worked to the activity log; a refused one changes nothing, so it is
    only logged."""
    if result.restored:
        await _record(databases, admin, action, result.user_id, now)
    else:
        log.info("admin restore refused", extra={"action": action.value})
    return RestoreOut(restored=result.restored, message=result.message)


async def restore_business(
    databases: Databases, kb: KnowledgeBase | None, kb_required: bool, admin: CurrentUser,
    business_id: str, now: datetime | None = None,
) -> RestoreOut:
    """Restore: bring back a business the founder deleted, inside its 30 days."""
    now = now or datetime.now(UTC)
    result = await privacy.restore_business(
        databases, business_id, kb=kb, kb_required=kb_required, now=now
    )
    return await _after_restore(databases, admin, AdminAction.RESTORED_BUSINESS, result, now)


async def restore_account(
    databases: Databases, kb: KnowledgeBase | None, kb_required: bool, admin: CurrentUser,
    user_id: str, now: datetime | None = None,
) -> RestoreOut:
    """Restore: bring back an account the founder deleted and the businesses deleted with it,
    inside its 30 days. Autopay that was stopped stays stopped."""
    now = now or datetime.now(UTC)
    result = await privacy.restore_account(
        databases, user_id, kb=kb, kb_required=kb_required, now=now
    )
    return await _after_restore(databases, admin, AdminAction.RESTORED_ACCOUNT, result, now)


async def activity(databases: Databases) -> list[ActivityOut]:
    """The newest 50 entries of the activity log."""
    rows = await repository.recent(databases.get("alpha"), MAX_ACTIVITY_SHOWN)
    return [
        ActivityOut(
            activity_id=row["activity_id"],
            admin_user_id=row["admin_user_id"],
            action=row["action"],
            subject_user_id=row["subject_user_id"],
            created_at=row["created_at"],
        )
        for row in rows
    ]
