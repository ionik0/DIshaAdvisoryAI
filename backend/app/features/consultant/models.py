"""Models for consultant calls: the Personalised Call page and a founder's call requests."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, StringConstraints

from app.core.models import InputModel
from app.features.consultant.config import MAX_NOTE_CHARS

# Spaces around the note are dropped; a note of spaces only counts as no note.
CallNote = Annotated[str, StringConstraints(strip_whitespace=True, max_length=MAX_NOTE_CHARS)]


class CallRequestInput(InputModel):
    """POST /api/businesses/{business_id}/call-requests."""

    note: CallNote | None = None  # for example "pricing for my tiffin service"


class CallStatus(StrEnum):
    REQUESTED = "requested"  # waiting for Disha to get in touch
    DONE = "done"  # the call took place (set by Disha, later in the admin dashboard)
    CANCELLED = "cancelled"  # by the founder or by Disha; the call went back to the plan


class CallRequestOut(BaseModel):
    request_id: str
    business_id: str
    note: str | None
    status: CallStatus
    created_at: datetime
    closed_at: datetime | None


class QueuedCall(BaseModel):
    """A call request as the admin Calls queue sees it (no period_start; the founder's ID so the
    admin API can add their name from Clerk)."""

    request_id: str
    business_id: str
    user_id: str | None  # None only if the account was removed while the row waits for deletion
    note: str | None
    status: CallStatus
    created_at: datetime
    closed_at: datetime | None


class ContactOut(BaseModel):
    """Disha's contact details from settings. None: not given yet (calling turns on later)."""

    phone: str | None
    email: str | None
    topmate_url: str | None  # where extra calls are booked and paid


class ConsultantOut(BaseModel):
    """GET /api/consultant: the Personalised Call page."""

    contact: ContactOut
    calls_in_plan: int  # per plan period (Pro: per month); 0 on Free
    calls_left: int
    refills_at: datetime | None  # when the next period's calls start; None: they never refill
    extra_call_inr: int  # an extra call on Topmate
    extra_call_promo_inr: int  # the same with a promo code
