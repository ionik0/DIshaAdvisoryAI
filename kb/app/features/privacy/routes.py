"""POST /privacy/hide, /privacy/restore and /privacy/delete. Signed by the backend (HMAC);
mounted inside the signed router. Only the backend's DPDP job calls them."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.db import get_writer
from app.core.ports import WriteDatabase
from app.features.privacy import service
from app.features.privacy.models import BusinessRequest, DeleteRequest, PrivacyResult

router = APIRouter(prefix="/privacy")


@router.post("/hide")
async def hide(body: BusinessRequest,
               writer: Annotated[WriteDatabase, Depends(get_writer)]) -> PrivacyResult:
    return await service.hide(writer, body.business_id)


@router.post("/restore")
async def restore(body: BusinessRequest,
                  writer: Annotated[WriteDatabase, Depends(get_writer)]) -> PrivacyResult:
    return await service.restore(writer, body.business_id)


@router.post("/delete")
async def delete(body: DeleteRequest,
                 writer: Annotated[WriteDatabase, Depends(get_writer)]) -> PrivacyResult:
    return await service.delete(writer, body.business_id)
