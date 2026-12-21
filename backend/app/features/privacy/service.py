"""Privacy (DPDP deletion): the only entry point other code may call.

A founder can delete one business or their whole account (docs/ANSWERS.md, rows 76-78):
1. delete_business() / delete_account(): the data is hidden at once. Every list and the board
   already skip rows marked deleted, and a deleted account can't use the app (consent refuses it).
2. Until GRACE_DAYS (30) have passed, Disha can bring it back on request (restore_business(),
   restore_account(), run from the command line in purge.py).
3. purge(): the deletion job removes the rows for good, in every database: the sessions DB
   (messages, verdicts, agent outputs) and Alpha (usage, facts, sessions list, business; for an
   account also quotas, consent records and the user row). It also deletes the Clerk sign-in
   account. Without apply=True it only counts what is due (a dry run).

This is the only code that removes client data for good (CLAUDE.md Rule 0). Both developers
review every change to it before merge. It never runs from an HTTP request.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from app.core.db import Databases
from app.core.ports import AccountDirectory, AccountDirectoryError, PaymentGateway
from app.core.security import ApiError
from app.features.billing import service as billing
from app.features.businesses import service as businesses
from app.features.privacy import repository
from app.features.privacy.config import GRACE_DAYS, MAX_BUSINESSES_PER_ACCOUNT, MAX_PER_RUN
from app.features.privacy.models import (
    DeleteAccountInput,
    DeleteBusinessInput,
    DeletionOut,
    PurgeReport,
)
from app.features.sessions import service as sessions
from app.features.users import service as users
from app.features.users.service import CurrentUser

__all__ = [
    "DeleteAccountInput",
    "DeleteBusinessInput",
    "DeletionOut",
    "PurgeReport",
    "delete_account",
    "delete_business",
    "purge",
    "restore_account",
    "restore_business",
]

log = logging.getLogger(__name__)


def _cutoff(now: datetime) -> datetime:
    """Rows marked deleted before this moment are past the grace period."""
    return now - timedelta(days=GRACE_DAYS)


def _deletion_out(now: datetime, what: str) -> DeletionOut:
    deletes_on = (now + timedelta(days=GRACE_DAYS)).date()
    return DeletionOut(
        deletes_on=deletes_on,
        message=(
            f"{what} is deleted and hidden now. It will be removed for good on {deletes_on}. "
            "Until then, contact Disha if you deleted it by mistake."
        ),
    )


# --- requests from founders -------------------------------------------------------------------


async def delete_business(
    databases: Databases,
    user: CurrentUser,
    business_id: str,
    data: DeleteBusinessInput,
    now: datetime | None = None,
) -> DeletionOut:
    """Hide one of the founder's businesses and everything in it; removed for good later.
    404 if it isn't theirs. The typed name must match, so one stray click can't delete it."""
    business = await businesses.get(databases, user, business_id)  # 404 if not theirs
    if data.confirm_name.strip() != business.name.strip():
        raise ApiError(422, "confirm_mismatch", "Type the business name exactly to confirm.")
    now = now or datetime.now(UTC)
    changed = await repository.mark_business_deleted(
        databases.get("alpha"), user.user_id, business_id, now
    )
    if changed == 0:  # deleted a moment ago by another request
        raise ApiError(404, "not_found", "Business not found.")
    log.info("business deletion requested")
    return _deletion_out(now, "The business")


async def delete_account(
    databases: Databases,
    gateway: PaymentGateway | None,
    user: CurrentUser,
    data: DeleteAccountInput,
    now: datetime | None = None,
) -> DeletionOut:
    """Hide the founder's account and all their businesses; removed for good later, with their
    Clerk sign-in account. Asking again changes nothing (the first time counts)."""
    _ = data  # the model already checked that they typed DELETE
    now = now or datetime.now(UTC)
    await users.get_me(databases, user)  # makes sure the user row exists, so it can be marked
    # First, so nobody is charged for an account they deleted. If the payment provider can't be
    # reached this stops with a 503 and nothing is deleted; the founder can try again.
    await billing.stop_autopay(databases, gateway, user.user_id, now)
    await repository.mark_account_deleted(databases.get("alpha"), user.user_id, now)
    log.info("account deletion requested")
    return _deletion_out(now, "Your account")


# --- restoring (Disha, on request, within the grace period) ----------------------------------


async def restore_business(
    databases: Databases, business_id: str, now: datetime | None = None
) -> str:
    """Bring back a deleted business. Returns a short result for the person running it."""
    now = now or datetime.now(UTC)
    alpha = databases.get("alpha")
    row = await repository.get_deleted_business(alpha, business_id)
    if row is None:
        return "Not found, or not deleted."
    if row["owner_deleted_at"] is not None:
        return "The owner's account is deleted too: restore the account instead."
    if await repository.restore_business(alpha, business_id, _cutoff(now), now) == 0:
        return f"Too late: it was deleted more than {GRACE_DAYS} days ago."
    log.info("business restored")
    return "Restored."


async def restore_account(databases: Databases, user_id: str, now: datetime | None = None) -> str:
    """Bring back a deleted account and the businesses deleted with it."""
    now = now or datetime.now(UTC)
    alpha = databases.get("alpha")
    row = await repository.get_deleted_user(alpha, user_id)
    if row is None:
        return "Not found, or not deleted."
    deleted_at = row["deleted_at"]
    if deleted_at < _cutoff(now):
        return f"Too late: it was deleted more than {GRACE_DAYS} days ago."
    count = await repository.restore_account(alpha, user_id, deleted_at, _cutoff(now), now)
    log.info("account restored", extra={"businesses": count})
    return f"Restored, with {count} businesses."


# --- the deletion job -------------------------------------------------------------------------


async def purge(
    databases: Databases,
    accounts: AccountDirectory | None,
    apply: bool,
    now: datetime | None = None,
    limit: int = MAX_PER_RUN,
) -> PurgeReport:
    """Remove for good what was deleted more than GRACE_DAYS ago. Dry run unless apply=True."""
    now = now or datetime.now(UTC)
    cutoff = _cutoff(now)
    alpha = databases.get("alpha")
    report = PurgeReport(applied=apply)

    # 1. Businesses deleted on their own (or with an account).
    for business_id in await repository.businesses_due(alpha, cutoff, limit):
        if not apply:
            report.businesses += 1
            continue
        if await _purge_business(databases, business_id, cutoff, report):
            report.businesses += 1

    # 2. Accounts: only once none of their businesses is left.
    for user_id in await repository.users_due(alpha, cutoff, limit):
        owned = await repository.businesses_of_user(alpha, user_id, MAX_BUSINESSES_PER_ACCOUNT)
        if any(row["deleted_at"] is None or row["deleted_at"] >= cutoff for row in owned):
            # Should not happen (deleting an account hides all its businesses). Fail closed.
            log.error("account due but has a business that is not due; skipped")
            report.accounts_waiting += 1
            continue
        if accounts is None:
            log.warning("account deletion waits: CLERK_SECRET_KEY is not set")
            report.accounts_waiting += 1
            continue
        if not apply:
            report.accounts += 1
            continue
        if await _purge_account(databases, accounts, user_id, owned, cutoff, report):
            report.accounts += 1
        else:
            report.accounts_waiting += 1

    log.info(
        "deletion job done",
        extra={
            "applied": apply,
            "businesses": report.businesses,
            "accounts": report.accounts,
            "accounts_waiting": report.accounts_waiting,
            "rows": sum(report.rows.values()),
        },
    )
    return report


async def _purge_business(
    databases: Databases, business_id: str, cutoff: datetime, report: PurgeReport
) -> bool:
    """Remove one business everywhere. False if it was restored in the meantime."""
    alpha = databases.get("alpha")
    if not await repository.is_business_due(alpha, business_id, cutoff):
        return False
    params: dict[str, object] = {"business_id": business_id}

    # Its messages first, in every sessions DB its sessions used (rule 15: never guessed).
    for name in await repository.sessions_dbs_of_business(alpha, business_id):
        if name not in sessions.SESSIONS_DBS:
            raise RuntimeError("A chat points at a database that is not a sessions database.")
        messages_db = databases.get(name)
        for table, sql in repository.SESSIONS_DB_DELETES:
            report.add_rows(table, await repository.delete_rows(messages_db, sql, params))

    # Then Alpha; the business row last, and only if it is still deleted and past the cutoff.
    for table, sql in repository.ALPHA_BUSINESS_DELETES:
        statement_params = {**params, "cutoff": cutoff} if table == "businesses" else params
        report.add_rows(table, await repository.delete_rows(alpha, sql, statement_params))
    return True


async def _purge_account(
    databases: Databases,
    accounts: AccountDirectory,
    user_id: str,
    owned: list[dict[str, object]],
    cutoff: datetime,
    report: PurgeReport,
) -> bool:
    """Remove one account everywhere, Clerk included. False if it must wait for a later run."""
    alpha = databases.get("alpha")
    for row in owned:  # its businesses (all past the cutoff, checked by the caller)
        await _purge_business(databases, str(row["business_id"]), cutoff, report)
    params: dict[str, object] = {"user_id": user_id}
    for table, sql in repository.ALPHA_ACCOUNT_DELETES:
        report.add_rows(table, await repository.delete_rows(alpha, sql, params))

    unlinked = await repository.unlink_payments(alpha, user_id)
    report.add_rows("plan_orders (person removed)", unlinked)

    # The sign-in account before our user row: if Clerk fails, the user row stays as the
    # reminder and the next run tries again.
    try:
        await accounts.delete_account(user_id)
    except AccountDirectoryError:
        log.warning("account deletion waits: Clerk did not delete the sign-in account")
        return False
    report.add_rows("users", await repository.delete_user(alpha, user_id, cutoff))
    return True
