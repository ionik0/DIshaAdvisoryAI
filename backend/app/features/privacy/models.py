"""Models for privacy: deletion requests and the deletion job's report."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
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


@dataclass
class PurgeReport:
    """What one run of the deletion job did (or, in a dry run, would do). Counts only."""

    applied: bool
    businesses: int = 0  # businesses removed (or due, in a dry run)
    accounts: int = 0  # accounts removed (or due)
    accounts_waiting: int = 0  # due, but not removed this run (see the log for why)
    rows: dict[str, int] = field(default_factory=dict)  # rows removed per table

    def add_rows(self, table: str, count: int) -> None:
        self.rows[table] = self.rows.get(table, 0) + count
