"""Models for the admin dashboard: the overview, the founders list, one founder, the activity
log. Every endpoint returns one of these, listing exactly the fields sent (rule 24)."""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum

from pydantic import BaseModel

from app.features.billing.service import FounderBilling, PlanCount
from app.features.consultant.service import CallStatus
from app.features.plans.service import PlanId
from app.features.users.service import FounderCounts


class OverviewOut(BaseModel):
    """GET /api/admin/overview."""

    founders: FounderCounts
    businesses: int
    free_now: int  # founders on no paid plan right now
    plans: list[PlanCount]  # most bought first
    calls_waiting: int  # included-call requests not yet done or cancelled


class FounderRow(BaseModel):
    """One founder in the list: name and email from Clerk, the rest from our database."""

    user_id: str
    name: str | None
    email: str | None
    signed_up_at: datetime | None  # Clerk account created
    joined_at: datetime | None  # accepted the terms here; None: signed up but never got that far
    last_seen_on: date | None
    plan: PlanId
    plan_name: str
    plan_ends_at: datetime | None  # the "due date"; None on Free
    deleting: bool  # the founder deleted their account; it waits out its 30 days


class FoundersPage(BaseModel):
    """GET /api/admin/founders."""

    founders: list[FounderRow]
    offset: int
    has_more: bool


class FounderDetailOut(BaseModel):
    """GET /api/admin/founders/{user_id}."""

    user_id: str
    name: str | None
    email: str | None
    signed_up_at: datetime | None
    joined_at: datetime | None
    last_seen_on: date | None
    deleting: bool
    businesses: int
    billing: FounderBilling


class CallRow(BaseModel):
    """One request in the Calls queue: the request, the founder's name and email from Clerk
    (None when Clerk is not set up or not reachable), and the business name."""

    request_id: str
    user_id: str | None
    name: str | None
    email: str | None
    business_id: str
    business_name: str | None
    note: str | None
    status: CallStatus
    created_at: datetime
    closed_at: datetime | None


class CallsPage(BaseModel):
    """GET /api/admin/call-requests."""

    calls: list[CallRow]
    offset: int
    has_more: bool
    names_shown: bool  # False: Clerk was not available, so names and emails are missing


class AdminAction(StrEnum):
    LISTED_FOUNDERS = "listed_founders"
    SEARCHED_FOUNDERS = "searched_founders"  # the search text is never stored
    VIEWED_FOUNDER = "viewed_founder"
    CHECKED_PAYMENT = "checked_payment"  # Check with Razorpay (slice 2)
    MARKED_CALL_DONE = "marked_call_done"  # Calls queue (slice 3)
    CANCELLED_CALL = "cancelled_call"  # Calls queue (slice 3); the call went back to the plan


class ActivityOut(BaseModel):
    """GET /api/admin/activity: one thing an admin did."""

    activity_id: str
    admin_user_id: str
    action: AdminAction
    subject_user_id: str | None  # the founder it was about; None after their account is deleted
    created_at: datetime
