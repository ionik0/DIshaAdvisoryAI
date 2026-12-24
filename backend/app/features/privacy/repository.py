"""DB access for privacy: marking businesses and accounts deleted, restoring them, and the only
statements in the app that remove client data for good (DPDP deletion, CLAUDE.md Rule 0).

It also keeps the deletion records in the Maint DB, and marks restored copies of removed
businesses and accounts due again ("reapply"), so a restored backup can't bring them back.

This is the single place that knows every table holding a founder's data
(docs/DATA_MODEL.md, "Data protection"). When a feature adds a table with client data, add it
here too, or the deletion job will fail on its foreign key and say so.

Every statement is keyed by one business_id or one user_id, never more (Rule 0). The final
DELETE of a business or a user row also checks that it is still marked deleted and older than
the grace period, so a row restored in the meantime is never removed.
"""

from __future__ import annotations

from datetime import datetime
from typing import LiteralString

from app.core.ports import Database, Row

# --- marking deleted (from the API) -----------------------------------------------------------

_MARK_BUSINESS: LiteralString = (
    "UPDATE businesses SET deleted_at = :now, updated_at = :now "
    "WHERE business_id = :business_id AND user_id = :user_id AND deleted_at IS NULL"
)

# All of an account's businesses get the account's exact time, so restoring the account brings
# back these businesses and not ones the founder deleted earlier on their own.
_MARK_ALL_BUSINESSES: LiteralString = (
    "UPDATE businesses SET deleted_at = :now, updated_at = :now "
    "WHERE user_id = :user_id AND deleted_at IS NULL"
)

_MARK_USER: LiteralString = (
    "UPDATE users SET deleted_at = :now WHERE user_id = :user_id AND deleted_at IS NULL"
)


async def mark_business_deleted(
    alpha: Database, user_id: str, business_id: str, now: datetime
) -> int:
    params = {"business_id": business_id, "user_id": user_id, "now": now}
    return await alpha.execute(_MARK_BUSINESS, params)


async def mark_account_deleted(alpha: Database, user_id: str, now: datetime) -> None:
    """Hide all of the founder's businesses, then the account itself."""
    await alpha.execute(_MARK_ALL_BUSINESSES, {"user_id": user_id, "now": now})
    await alpha.execute(_MARK_USER, {"user_id": user_id, "now": now})


# --- restoring (by Disha, within the grace period) ---------------------------------------------

_GET_DELETED_BUSINESS: LiteralString = (
    "SELECT b.user_id, b.deleted_at, u.deleted_at AS owner_deleted_at FROM businesses b "
    "JOIN users u ON u.user_id = b.user_id "
    "WHERE b.business_id = :business_id AND b.deleted_at IS NOT NULL"
)

_RESTORE_BUSINESS: LiteralString = (
    "UPDATE businesses SET deleted_at = NULL, updated_at = :now "
    "WHERE business_id = :business_id AND deleted_at IS NOT NULL AND deleted_at >= :cutoff"
)

_GET_DELETED_USER: LiteralString = (
    "SELECT deleted_at FROM users WHERE user_id = :user_id AND deleted_at IS NOT NULL"
)

_RESTORE_USER: LiteralString = (
    "UPDATE users SET deleted_at = NULL "
    "WHERE user_id = :user_id AND deleted_at IS NOT NULL AND deleted_at >= :cutoff"
)

_RESTORE_ACCOUNT_BUSINESSES: LiteralString = (
    "UPDATE businesses SET deleted_at = NULL, updated_at = :now "
    "WHERE user_id = :user_id AND deleted_at = :deleted_at"
)


async def get_deleted_business(alpha: Database, business_id: str) -> Row | None:
    return await alpha.fetch_one(_GET_DELETED_BUSINESS, {"business_id": business_id})


async def restore_business(
    alpha: Database, business_id: str, cutoff: datetime, now: datetime
) -> int:
    params = {"business_id": business_id, "cutoff": cutoff, "now": now}
    return await alpha.execute(_RESTORE_BUSINESS, params)


async def get_deleted_user(alpha: Database, user_id: str) -> Row | None:
    return await alpha.fetch_one(_GET_DELETED_USER, {"user_id": user_id})


_BUSINESSES_DELETED_WITH: LiteralString = (
    "SELECT business_id FROM businesses WHERE user_id = :user_id AND deleted_at = :deleted_at "
    "ORDER BY created_at FETCH FIRST :limit ROWS ONLY"
)


async def businesses_deleted_with(
    alpha: Database, user_id: str, deleted_at: datetime, limit: int
) -> list[str]:
    """The businesses hidden together with the account (they carry its exact time)."""
    params = {"user_id": user_id, "deleted_at": deleted_at}
    rows = await alpha.fetch_all(_BUSINESSES_DELETED_WITH, params, limit=limit)
    return [row["business_id"] for row in rows]


async def restore_account(
    alpha: Database, user_id: str, deleted_at: datetime, cutoff: datetime, now: datetime
) -> int | None:
    """The account first (it is the check that the grace period hasn't passed), then the
    businesses that were hidden with it. Returns the businesses restored, or None when the
    account was not restored (the grace period ended just now)."""
    restored = await alpha.execute(_RESTORE_USER, {"user_id": user_id, "cutoff": cutoff})
    if restored == 0:
        return None
    params = {"user_id": user_id, "deleted_at": deleted_at, "now": now}
    return await alpha.execute(_RESTORE_ACCOUNT_BUSINESSES, params)


# --- what is waiting (admin Deletions page, read only, ANSWERS 131) ----------------------------

# Deleted accounts, soonest removed first, each with the businesses deleted together with it (they
# carry the account's exact time), in one round trip.
_WAITING_ACCOUNTS: LiteralString = (
    "SELECT u.user_id, u.deleted_at, (SELECT COUNT(*) FROM businesses b "
    "WHERE b.user_id = u.user_id AND b.deleted_at = u.deleted_at) AS businesses "
    "FROM users u WHERE u.deleted_at IS NOT NULL "
    "ORDER BY u.deleted_at, u.user_id OFFSET :offset ROWS FETCH FIRST :limit ROWS ONLY"
)

# Businesses deleted on their own: the owner's account is not deleted (a business of a deleted
# account comes back only with the account).
_WAITING_BUSINESSES: LiteralString = (
    "SELECT b.business_id, b.user_id, b.name, b.deleted_at FROM businesses b "
    "JOIN users u ON u.user_id = b.user_id "
    "WHERE b.deleted_at IS NOT NULL AND u.deleted_at IS NULL "
    "ORDER BY b.deleted_at, b.business_id OFFSET :offset ROWS FETCH FIRST :limit ROWS ONLY"
)


async def waiting(alpha: Database, accounts: bool, offset: int, limit: int) -> list[Row]:
    sql = _WAITING_ACCOUNTS if accounts else _WAITING_BUSINESSES
    return await alpha.fetch_all(sql, {"offset": offset}, limit=limit)


# --- what is due --------------------------------------------------------------------------------

_BUSINESSES_DUE: LiteralString = (
    "SELECT business_id FROM businesses WHERE deleted_at IS NOT NULL AND deleted_at < :cutoff "
    "ORDER BY deleted_at FETCH FIRST :limit ROWS ONLY"
)

_USERS_DUE: LiteralString = (
    "SELECT user_id FROM users WHERE deleted_at IS NOT NULL AND deleted_at < :cutoff "
    "ORDER BY deleted_at FETCH FIRST :limit ROWS ONLY"
)

_IS_BUSINESS_DUE: LiteralString = (
    "SELECT business_id FROM businesses "
    "WHERE business_id = :business_id AND deleted_at IS NOT NULL AND deleted_at < :cutoff"
)

_BUSINESSES_OF_USER: LiteralString = (
    "SELECT business_id, deleted_at FROM businesses WHERE user_id = :user_id "
    "ORDER BY created_at FETCH FIRST :limit ROWS ONLY"
)

_SESSIONS_DBS_OF_BUSINESS: LiteralString = (
    "SELECT DISTINCT messages_db FROM chats WHERE business_id = :business_id "
    "FETCH FIRST :limit ROWS ONLY"
)


async def businesses_due(alpha: Database, cutoff: datetime, limit: int) -> list[str]:
    rows = await alpha.fetch_all(_BUSINESSES_DUE, {"cutoff": cutoff}, limit=limit)
    return [row["business_id"] for row in rows]


async def users_due(alpha: Database, cutoff: datetime, limit: int) -> list[str]:
    rows = await alpha.fetch_all(_USERS_DUE, {"cutoff": cutoff}, limit=limit)
    return [row["user_id"] for row in rows]


async def is_business_due(alpha: Database, business_id: str, cutoff: datetime) -> bool:
    params = {"business_id": business_id, "cutoff": cutoff}
    return await alpha.fetch_one(_IS_BUSINESS_DUE, params) is not None


async def businesses_of_user(alpha: Database, user_id: str, limit: int) -> list[Row]:
    return await alpha.fetch_all(_BUSINESSES_OF_USER, {"user_id": user_id}, limit=limit)


async def sessions_dbs_of_business(alpha: Database, business_id: str) -> list[str]:
    rows = await alpha.fetch_all(_SESSIONS_DBS_OF_BUSINESS, {"business_id": business_id}, limit=10)
    return [row["messages_db"] for row in rows]


# --- removing for good ------------------------------------------------------------------------
# Children before parents (foreign keys). Each statement commits on its own; if a run stops
# half way, the business row is still there and the next run finishes the job.

# The sessions DB: agent outputs point at verdicts, so they go first.
SESSIONS_DB_DELETES: tuple[tuple[str, LiteralString], ...] = (
    ("agent_outputs", "DELETE FROM agent_outputs WHERE business_id = :business_id"),
    ("verdicts", "DELETE FROM verdicts WHERE business_id = :business_id"),
    ("messages", "DELETE FROM messages WHERE business_id = :business_id"),
)

# Alpha: everything that points at the business, then the business itself (guarded).
ALPHA_BUSINESS_DELETES: tuple[tuple[str, LiteralString], ...] = (
    ("model_usage", "DELETE FROM model_usage WHERE business_id = :business_id"),
    ("business_facts", "DELETE FROM business_facts WHERE business_id = :business_id"),
    ("documents", "DELETE FROM documents WHERE business_id = :business_id"),
    ("call_requests", "DELETE FROM call_requests WHERE business_id = :business_id"),
    ("chats", "DELETE FROM chats WHERE business_id = :business_id"),
    (
        "businesses",
        "DELETE FROM businesses WHERE business_id = :business_id "
        "AND deleted_at IS NOT NULL AND deleted_at < :cutoff",
    ),
)

# Alpha: an account's own rows, after all its businesses are gone. The user row last (guarded).
ALPHA_ACCOUNT_DELETES: tuple[tuple[str, LiteralString], ...] = (
    ("allowance_usage", "DELETE FROM allowance_usage WHERE user_id = :user_id"),
    ("consent_records", "DELETE FROM consent_records WHERE user_id = :user_id"),
)

# Payment records are kept for the accounts, but no longer say who paid (docs/DECISIONS.md).
_UNLINK_PAYMENTS: LiteralString = (
    "UPDATE plan_orders SET user_id = NULL, link_url = NULL WHERE user_id = :user_id"
)
_UNLINK_SUBSCRIPTIONS: LiteralString = (
    "UPDATE subscriptions SET user_id = NULL, link_url = NULL WHERE user_id = :user_id"
)
# The admin activity log keeps what an admin did, but no longer says about whom.
_UNLINK_ADMIN_ACTIVITY: LiteralString = (
    "UPDATE admin_activity SET subject_user_id = NULL WHERE subject_user_id = :user_id"
)

_DELETE_USER: LiteralString = (
    "DELETE FROM users WHERE user_id = :user_id "
    "AND deleted_at IS NOT NULL AND deleted_at < :cutoff"
)


async def delete_rows(database: Database, sql: LiteralString, params: dict[str, object]) -> int:
    """Run one of the DELETE statements above. Returns the rows removed."""
    return await database.execute(sql, params)


async def unlink_payments(alpha: Database, user_id: str) -> int:
    """Remove the person from their payments and subscriptions. Returns how many payments."""
    await alpha.execute(_UNLINK_SUBSCRIPTIONS, {"user_id": user_id})
    return await alpha.execute(_UNLINK_PAYMENTS, {"user_id": user_id})


async def unlink_admin_activity(alpha: Database, user_id: str) -> int:
    """Remove the person from the admin activity log. Returns how many entries."""
    return await alpha.execute(_UNLINK_ADMIN_ACTIVITY, {"user_id": user_id})


async def delete_user(alpha: Database, user_id: str, cutoff: datetime) -> int:
    return await alpha.execute(_DELETE_USER, {"user_id": user_id, "cutoff": cutoff})


# --- deletion records (the Maint DB) ----------------------------------------------------------
# One row per business or account removed for good: its ID, its kind and the date, nothing else.
# Kept in the Maint DB, so restoring Alpha or the KB from an older backup can't erase it.

KIND_BUSINESS = "business"
KIND_ACCOUNT = "account"

# Saving a record twice keeps the first date (a run that stopped half way is run again).
_RECORD_DELETION: LiteralString = (
    "MERGE INTO deletion_records r "
    "USING (SELECT :subject_id AS subject_id FROM dual) s ON (r.subject_id = s.subject_id) "
    "WHEN NOT MATCHED THEN INSERT (subject_id, kind, removed_at) "
    "VALUES (:subject_id, :kind, :removed_at)"
)

# Read page by page in ID order: each page starts after the last ID of the one before.
_RECORDS_PAGE: LiteralString = (
    "SELECT subject_id, kind FROM deletion_records WHERE subject_id > :after "
    "ORDER BY subject_id FETCH FIRST :limit ROWS ONLY"
)

# Sorts before every business ID (hex) and every user ID (user_...). Not "", which Oracle
# treats as NULL, so "subject_id > ''" would match nothing.
FIRST_PAGE_AFTER = "!"


async def record_deletion(
    maint: Database, subject_id: str, kind: str, removed_at: datetime
) -> None:
    params = {"subject_id": subject_id, "kind": kind, "removed_at": removed_at}
    await maint.execute(_RECORD_DELETION, params)


async def deletion_records_page(maint: Database, after: str, limit: int) -> list[Row]:
    return await maint.fetch_all(_RECORDS_PAGE, {"after": after}, limit=limit)


# --- re-applying deletions after a restore ----------------------------------------------------
# A restored backup can bring back a business or account that was already removed for good.
# These mark it deleted again, with a time past the grace period, so the next "run --apply"
# removes it through the same reviewed statements above. They never delete anything themselves.

_BUSINESS_PRESENT: LiteralString = (
    "SELECT business_id FROM businesses WHERE business_id = :business_id"
)
_USER_PRESENT: LiteralString = "SELECT user_id FROM users WHERE user_id = :user_id"

_MARK_BUSINESS_DUE: LiteralString = (
    "UPDATE businesses SET deleted_at = :due, updated_at = :now "
    "WHERE business_id = :business_id AND (deleted_at IS NULL OR deleted_at > :due)"
)
_MARK_USER_DUE: LiteralString = (
    "UPDATE users SET deleted_at = :due "
    "WHERE user_id = :user_id AND (deleted_at IS NULL OR deleted_at > :due)"
)


async def business_present(alpha: Database, business_id: str) -> bool:
    return await alpha.fetch_one(_BUSINESS_PRESENT, {"business_id": business_id}) is not None


async def user_present(alpha: Database, user_id: str) -> bool:
    return await alpha.fetch_one(_USER_PRESENT, {"user_id": user_id}) is not None


async def mark_business_due(
    alpha: Database, business_id: str, due: datetime, now: datetime
) -> int:
    params = {"business_id": business_id, "due": due, "now": now}
    return await alpha.execute(_MARK_BUSINESS_DUE, params)


async def mark_user_due(alpha: Database, user_id: str, due: datetime) -> int:
    return await alpha.execute(_MARK_USER_DUE, {"user_id": user_id, "due": due})
