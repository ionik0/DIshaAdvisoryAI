"""Privacy (DPDP deletion): the only entry point other code may call.

A founder can delete one business or their whole account (docs/ANSWERS.md, rows 76-78):
1. delete_business() / delete_account(): the data is hidden at once. Every list and the board
   already skip rows marked deleted, and a deleted account can't use the app (consent refuses it).
2. Until GRACE_DAYS (30) have passed, Disha can bring it back on request (restore_business(),
   restore_account(), run from the command line in purge.py or the admin Deletions page, which
   also lists what is waiting: waiting()).
3. purge(): the deletion job removes the rows for good, in every database: the sessions DB
   (messages, verdicts, agent outputs) and Alpha (usage, facts, sessions list, business; for an
   account also quotas, consent records and the user row). It also deletes the Clerk sign-in
   account. Without apply=True it only counts what is due (a dry run).

The KB (kb/ service) holds each business's uploaded files. It follows the same steps: hidden at
the founder's delete, shown again on a restore, deleted for good by the job (kb/CLAUDE.md).
Before removing anything, the job saves a deletion record (ID and date only) in the Maint DB.
After any restore of Alpha or the KB from a backup, reapply() marks every recorded business and
account that came back as due again, and asks the KB to delete their files again.

This is the only code that removes client data for good (CLAUDE.md Rule 0). Both developers
review every change to it before merge. It never runs from an HTTP request.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta

from app.core.db import Databases, DatabaseUnavailableError
from app.core.ports import (
    AccountDirectory,
    AccountDirectoryError,
    Database,
    KnowledgeBase,
    KnowledgeBaseError,
    PaymentGateway,
)
from app.core.security import ApiError
from app.features.billing import service as billing
from app.features.businesses import service as businesses
from app.features.privacy import repository
from app.features.privacy.config import (
    GRACE_DAYS,
    MAX_BUSINESSES_PER_ACCOUNT,
    MAX_PER_RUN,
    REAPPLY_PAGE,
)
from app.features.privacy.models import (
    DeleteAccountInput,
    DeleteBusinessInput,
    DeletionOut,
    PurgeRefusedError,
    PurgeReport,
    ReapplyReport,
    RestoreResult,
    WaitingDeletion,
)
from app.features.sessions import service as sessions
from app.features.users import service as users
from app.features.users.service import CurrentUser

__all__ = [
    "DeleteAccountInput",
    "DeleteBusinessInput",
    "DeletionOut",
    "PurgeRefusedError",
    "PurgeReport",
    "ReapplyReport",
    "RestoreResult",
    "WaitingDeletion",
    "delete_account",
    "delete_business",
    "purge",
    "reapply",
    "restore_account",
    "restore_business",
    "waiting",
]

log = logging.getLogger(__name__)

# Answers for the person running a restore. The restore stops before changing anything, so the
# KB and Alpha never disagree about whether a business is deleted.
_NO_KB = "The KB is not set up here (KB_URL), so its files can't be restored. Nothing changed."
_KB_DOWN = "The KB did not answer, so nothing changed. Try again later."
_KB_SKIPPED = " The KB is not set up here, so it was not asked (development only)."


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
    *,
    kb: KnowledgeBase | None,
    now: datetime | None = None,
) -> DeletionOut:
    """Hide one of the founder's businesses and everything in it; removed for good later.
    404 if it isn't theirs. The typed name must match, so one stray click can't delete it.
    kb is None when the KB is not set up here."""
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
    await _hide_in_kb(kb, [business_id])
    return _deletion_out(now, "The business")


async def delete_account(
    databases: Databases,
    gateway: PaymentGateway | None,
    user: CurrentUser,
    data: DeleteAccountInput,
    *,
    kb: KnowledgeBase | None,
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
    alpha = databases.get("alpha")
    await repository.mark_account_deleted(alpha, user.user_id, now)
    log.info("account deletion requested")
    if kb is not None:
        owned = await repository.businesses_of_user(alpha, user.user_id, MAX_BUSINESSES_PER_ACCOUNT)
        await _hide_in_kb(kb, [str(row["business_id"]) for row in owned])
    return _deletion_out(now, "Your account")


async def _hide_in_kb(kb: KnowledgeBase | None, business_ids: list[str]) -> None:
    """Ask the KB to stop using these businesses' files, all at once (rule 37).

    The founder's deletion has already happened in Alpha, and nobody can ask the board about a
    deleted business, so a KB that doesn't answer only logs a warning: the deletion job deletes
    the files for good after the grace period anyway. Hiding twice changes nothing.
    """
    if kb is None or not business_ids:
        return
    calls = [kb.hide_business(business_id) for business_id in business_ids]
    results = await asyncio.gather(*calls, return_exceptions=True)
    _raise_unexpected(results)
    failed = sum(1 for result in results if isinstance(result, KnowledgeBaseError))
    if failed:
        log.warning("kb did not hide some businesses; the deletion job deletes them later",
                    extra={"failed": failed})


def _raise_unexpected(results: Iterable[object]) -> None:
    """KnowledgeBaseError is expected (the KB is down). Anything else is a bug: raise it."""
    for result in results:
        if isinstance(result, BaseException) and not isinstance(result, KnowledgeBaseError):
            raise result


# --- restoring (Disha, on request, within the grace period) ----------------------------------


async def restore_business(
    databases: Databases,
    business_id: str,
    *,
    kb: KnowledgeBase | None,
    kb_required: bool,
    now: datetime | None = None,
) -> RestoreResult:
    """Bring back a deleted business, in the KB first, then in Alpha. The result says whether it
    was restored, with a short message for the person running it. kb_required (production)
    refuses to restore without the KB."""
    now = now or datetime.now(UTC)
    alpha = databases.get("alpha")
    row = await repository.get_deleted_business(alpha, business_id)
    if row is None:
        return RestoreResult(False, "Not found, or not deleted.")
    owner = row["user_id"]
    if row["owner_deleted_at"] is not None:
        return RestoreResult(
            False, "The owner's account is deleted too: restore the account instead.", owner
        )
    too_late = RestoreResult(
        False, f"Too late: it was deleted more than {GRACE_DAYS} days ago.", owner
    )
    if row["deleted_at"] < _cutoff(now):
        return too_late
    if kb is None and kb_required:
        return RestoreResult(False, _NO_KB, owner)
    if kb is not None:
        try:
            await kb.restore_business(business_id)
        except KnowledgeBaseError:
            log.warning("restore stopped: the kb did not answer")
            return RestoreResult(False, _KB_DOWN, owner)
    if await repository.restore_business(alpha, business_id, _cutoff(now), now) == 0:
        await _hide_in_kb(kb, [business_id])  # the grace period ended just now: hide it again
        return too_late
    log.info("business restored")
    message = "Restored." if kb is not None else "Restored." + _KB_SKIPPED
    return RestoreResult(True, message, owner)


async def restore_account(
    databases: Databases,
    user_id: str,
    *,
    kb: KnowledgeBase | None,
    kb_required: bool,
    now: datetime | None = None,
) -> RestoreResult:
    """Bring back a deleted account and the businesses deleted with it: their KB files first,
    then Alpha. If the KB fails for any of them, Alpha is not changed and Disha tries again."""
    now = now or datetime.now(UTC)
    alpha = databases.get("alpha")
    row = await repository.get_deleted_user(alpha, user_id)
    if row is None:
        return RestoreResult(False, "Not found, or not deleted.")
    deleted_at = row["deleted_at"]
    too_late = RestoreResult(
        False, f"Too late: it was deleted more than {GRACE_DAYS} days ago.", user_id
    )
    if deleted_at < _cutoff(now):
        return too_late
    if kb is None and kb_required:
        return RestoreResult(False, _NO_KB, user_id)
    if kb is not None:
        business_ids = await repository.businesses_deleted_with(
            alpha, user_id, deleted_at, MAX_BUSINESSES_PER_ACCOUNT
        )
        calls = [kb.restore_business(business_id) for business_id in business_ids]
        results = await asyncio.gather(*calls, return_exceptions=True)
        _raise_unexpected(results)
        if any(isinstance(result, KnowledgeBaseError) for result in results):
            log.warning("restore stopped: the kb did not answer")
            return RestoreResult(False, _KB_DOWN, user_id)
    count = await repository.restore_account(alpha, user_id, deleted_at, _cutoff(now), now)
    if count is None:
        return too_late  # the grace period ended just now (the job deletes the KB files with
        # the account)
    log.info("account restored", extra={"businesses": count})
    message = f"Restored, with {count} businesses."
    return RestoreResult(True, message if kb is not None else message + _KB_SKIPPED, user_id)


async def waiting(
    databases: Databases, accounts: bool, offset: int, limit: int, now: datetime | None = None
) -> list[WaitingDeletion]:
    """Deleted accounts (with the businesses deleted with them), or businesses deleted on their
    own, soonest removed first (admin Deletions page). Read only."""
    now = now or datetime.now(UTC)
    cutoff = _cutoff(now)
    rows = await repository.waiting(databases.get("alpha"), accounts, offset, limit)
    out = []
    for row in rows:
        deleted_at = row["deleted_at"]
        out.append(
            WaitingDeletion(
                kind="account" if accounts else "business",
                user_id=row["user_id"],
                business_id=None if accounts else row["business_id"],
                business_name=None if accounts else row["name"],
                businesses=int(row["businesses"]) if accounts else 0,
                deleted_at=deleted_at,
                removed_after=deleted_at + timedelta(days=GRACE_DAYS),
                can_restore=deleted_at >= cutoff,
            )
        )
    return out


# --- the deletion job -------------------------------------------------------------------------


async def purge(
    databases: Databases,
    accounts: AccountDirectory | None,
    apply: bool,
    *,
    kb: KnowledgeBase | None,
    kb_required: bool,
    now: datetime | None = None,
    limit: int = MAX_PER_RUN,
) -> PurgeReport:
    """Remove for good what was deleted more than GRACE_DAYS ago. Dry run unless apply=True.

    With apply=True it refuses to start (PurgeRefusedError) without the Maint DB, where each
    deletion is recorded first, and, when kb_required (production), without the KB.
    """
    now = now or datetime.now(UTC)
    cutoff = _cutoff(now)
    alpha = databases.get("alpha")
    report = PurgeReport(applied=apply)
    maint = _ready_to_remove(databases, kb, kb_required) if apply else None

    # 1. Businesses deleted on their own (or with an account).
    for business_id in await repository.businesses_due(alpha, cutoff, limit):
        if maint is None:  # dry run
            report.businesses += 1
            continue
        if await _purge_business(databases, maint, kb, business_id, cutoff, now, report):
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
        if maint is None:  # dry run
            report.accounts += 1
            continue
        if await _purge_account(databases, maint, kb, accounts, user_id, owned, cutoff, now,
                                report):
            report.accounts += 1
        else:
            report.accounts_waiting += 1

    log.info(
        "deletion job done",
        extra={
            "applied": apply,
            "businesses": report.businesses,
            "businesses_waiting": report.businesses_waiting,
            "accounts": report.accounts,
            "accounts_waiting": report.accounts_waiting,
            "rows": sum(report.rows.values()),
        },
    )
    return report


def _ready_to_remove(
    databases: Databases, kb: KnowledgeBase | None, kb_required: bool
) -> Database:
    """The Maint DB, if everything the job needs to remove data is set up. Fails closed."""
    try:
        maint = databases.get("maint")
    except DatabaseUnavailableError as exc:
        raise PurgeRefusedError(
            "The Maint DB is not set up (DB_MAINT_DSN, _USER, _PASSWORD), so deletions can't be "
            "recorded. Nothing was removed."
        ) from exc
    if kb is None:
        if kb_required:
            raise PurgeRefusedError(
                "The KB is not set up (KB_URL, KB_API_KEY), so its files can't be deleted. "
                "Nothing was removed."
            )
        log.warning("KB_URL is empty: the kb is not asked to delete (development only)")
    return maint


async def _purge_business(
    databases: Databases,
    maint: Database,
    kb: KnowledgeBase | None,
    business_id: str,
    cutoff: datetime,
    now: datetime,
    report: PurgeReport,
) -> bool:
    """Remove one business everywhere. False if it was restored in the meantime, or if the KB
    did not delete its files (it then waits for the next run, with everything still in place)."""
    alpha = databases.get("alpha")
    if not await repository.is_business_due(alpha, business_id, cutoff):
        return False
    # The record first: if anything below stops half way, it is already remembered.
    await repository.record_deletion(maint, business_id, repository.KIND_BUSINESS, now)
    # Then the KB, before our own rows: if it fails, the business row stays as the reminder.
    if kb is not None:
        try:
            await kb.delete_business(business_id)
        except KnowledgeBaseError:
            log.warning("business deletion waits: the kb did not delete its files")
            report.businesses_waiting += 1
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
    maint: Database,
    kb: KnowledgeBase | None,
    accounts: AccountDirectory,
    user_id: str,
    owned: list[dict[str, object]],
    cutoff: datetime,
    now: datetime,
    report: PurgeReport,
) -> bool:
    """Remove one account everywhere, Clerk included. False if it must wait for a later run."""
    alpha = databases.get("alpha")
    for row in owned:  # its businesses (all past the cutoff, checked by the caller)
        business_id = str(row["business_id"])
        if not await _purge_business(databases, maint, kb, business_id, cutoff, now, report):
            return False  # the KB kept one: the account waits, so nothing points at a gap
    await repository.record_deletion(maint, user_id, repository.KIND_ACCOUNT, now)
    params: dict[str, object] = {"user_id": user_id}
    for table, sql in repository.ALPHA_ACCOUNT_DELETES:
        report.add_rows(table, await repository.delete_rows(alpha, sql, params))

    unlinked = await repository.unlink_payments(alpha, user_id)
    report.add_rows("plan_orders (person removed)", unlinked)
    unlinked = await repository.unlink_admin_activity(alpha, user_id)
    report.add_rows("admin_activity (person removed)", unlinked)

    # The sign-in account before our user row: if Clerk fails, the user row stays as the
    # reminder and the next run tries again.
    try:
        await accounts.delete_account(user_id)
    except AccountDirectoryError:
        log.warning("account deletion waits: Clerk did not delete the sign-in account")
        return False
    report.add_rows("users", await repository.delete_user(alpha, user_id, cutoff))
    return True


# --- after a restore from a backup ------------------------------------------------------------


async def reapply(
    databases: Databases,
    apply: bool,
    *,
    kb: KnowledgeBase | None,
    kb_required: bool,
    now: datetime | None = None,
) -> ReapplyReport:
    """Remove again what was removed for good before a backup was restored.

    For every deletion record in the Maint DB: a business or account found in Alpha again is
    marked deleted with a time past the grace period, so the next purge removes it through the
    same reviewed statements; and the KB is asked to delete each business's files again (a KB
    backup may hold them). Dry run unless apply=True: it then only counts what came back.
    """
    now = now or datetime.now(UTC)
    try:
        maint = databases.get("maint")
    except DatabaseUnavailableError as exc:
        raise PurgeRefusedError(
            "The Maint DB is not set up (DB_MAINT_DSN, _USER, _PASSWORD): it holds the deletion "
            "records. Nothing changed."
        ) from exc
    if apply and kb is None and kb_required:
        raise PurgeRefusedError("The KB is not set up (KB_URL, KB_API_KEY). Nothing changed.")
    alpha = databases.get("alpha")
    due = _cutoff(now) - timedelta(days=1)  # past the grace period, so the next purge takes it
    report = ReapplyReport(applied=apply)

    after = repository.FIRST_PAGE_AFTER
    while True:
        page = await repository.deletion_records_page(maint, after, REAPPLY_PAGE)
        for row in page:
            report.records += 1
            subject_id, kind = str(row["subject_id"]), str(row["kind"])
            if kind == repository.KIND_BUSINESS:
                await _reapply_business(alpha, kb, subject_id, apply, due, now, report)
            elif kind == repository.KIND_ACCOUNT:
                if await repository.user_present(alpha, subject_id):
                    report.accounts_back += 1
                    if apply:
                        await repository.mark_user_due(alpha, subject_id, due)
            else:
                raise RuntimeError("A deletion record has an unknown kind.")
        if len(page) < REAPPLY_PAGE:
            break
        after = str(page[-1]["subject_id"])

    log.info(
        "reapply done",
        extra={
            "applied": apply,
            "records": report.records,
            "businesses_back": report.businesses_back,
            "accounts_back": report.accounts_back,
            "kb_deleted": report.kb_deleted,
            "kb_failed": report.kb_failed,
        },
    )
    return report


async def _reapply_business(
    alpha: Database,
    kb: KnowledgeBase | None,
    business_id: str,
    apply: bool,
    due: datetime,
    now: datetime,
    report: ReapplyReport,
) -> None:
    if await repository.business_present(alpha, business_id):
        report.businesses_back += 1
        if apply:
            await repository.mark_business_due(alpha, business_id, due, now)
    if apply and kb is not None:
        try:
            await kb.delete_business(business_id)
            report.kb_deleted += 1
        except KnowledgeBaseError:
            log.warning("reapply: the kb did not delete a business's files")
            report.kb_failed += 1
