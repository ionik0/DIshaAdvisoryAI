"""Models for privacy: deletion requests and the deletion job's report."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.core.models import InputModel


class DeleteBusinessInput(InputModel):
    """POST /api/privacy/businesses/{id}/delete. The founder types the business's name."""

    confirm_name: str = Field(min_length=1, max_length=80)


class DeleteAccountInput(InputModel):
    """POST /api/privacy/account/delete. The founder types DELETE."""

    confirm: Literal["DELETE"]


class DeletionOut(BaseModel):
    """What happens next: hidden now, removed for good on `deletes_on`."""

    deletes_on: date
    message: str


@dataclass(frozen=True)
class RestoreResult:
    """What a restore did. `message` is for the person who ran it (command line or admin site)."""

    restored: bool
    message: str
    user_id: str | None = None  # the founder it belongs to, when known


class WaitingDeletion(BaseModel):
    """A business or account a founder deleted, waiting out the grace period (admin Deletions
    page). Read only; nothing here can remove data."""

    kind: Literal["account", "business"]
    user_id: str  # the founder (for an account, the account itself)
    business_id: str | None  # None for an account
    business_name: str | None  # None for an account
    businesses: int  # an account: businesses deleted with it (a restore brings them back)
    deleted_at: datetime
    removed_after: datetime  # deleted_at + the grace period; the next job run after this removes it
    can_restore: bool  # still inside the grace period


@dataclass
class PurgeReport:
    """What one run of the deletion job did (or, in a dry run, would do). Counts only."""

    applied: bool
    businesses: int = 0  # businesses removed (or due, in a dry run)
    accounts: int = 0  # accounts removed (or due)
    businesses_waiting: int = 0  # due, but the KB did not delete its files this run
    accounts_waiting: int = 0  # due, but not removed this run (see the log for why)
    rows: dict[str, int] = field(default_factory=dict)  # rows removed per table

    def add_rows(self, table: str, count: int) -> None:
        self.rows[table] = self.rows.get(table, 0) + count


@dataclass
class ReapplyReport:
    """What one "reapply" did (or, in a dry run, found). Counts only."""

    applied: bool
    records: int = 0  # deletion records read
    businesses_back: int = 0  # recorded businesses found in Alpha again (marked due if applied)
    accounts_back: int = 0  # recorded accounts found in Alpha again (marked due if applied)
    kb_deleted: int = 0  # businesses whose KB files were deleted again
    kb_failed: int = 0  # businesses the KB did not answer for (run reapply again)


class PurgeRefusedError(Exception):
    """The deletion job won't remove anything, because something it needs is missing (the
    Maint DB for deletion records, or the KB in production). The message says what to set."""
