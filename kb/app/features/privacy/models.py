"""Requests and answers of the privacy endpoints, called only by the backend's DPDP job."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.core.models import BUSINESS_ID, InputModel


class BusinessRequest(InputModel):
    business_id: str = Field(pattern=BUSINESS_ID)


class DeleteRequest(BusinessRequest):
    # Must be typed out, so a hide or restore call sent to the wrong path can't delete anything.
    confirm: Literal["delete permanently"]


class PrivacyResult(BaseModel):
    business_id: str
    action: Literal["hide", "restore", "delete"]
    passages: int  # private passages hidden, shown again or deleted
    feedback: int = 0  # feedback rows deleted (delete only)
