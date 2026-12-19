"""POST /documents and POST /documents/delete. Signed by the backend (HMAC); mounted inside the
signed router. The file, its text and its name are never logged. The backend should call upload
from a background job: a 25-page file takes some seconds to read and embed."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.db import get_reader, get_writer
from app.core.engines import Engines, get_engines
from app.core.models import india_today
from app.core.ports import ReadDatabase, WriteDatabase
from app.features.documents import service
from app.features.documents.models import DeleteRequest, DeleteResult, UploadRequest, UploadResult

router = APIRouter()


@router.post("/documents")
async def upload(
    body: UploadRequest,
    reader: Annotated[ReadDatabase, Depends(get_reader)],
    writer: Annotated[WriteDatabase, Depends(get_writer)],
    engines: Annotated[Engines, Depends(get_engines)],
) -> UploadResult:
    return await service.upload(reader, writer, engines, body, india_today())


@router.post("/documents/delete")
async def delete(
    body: DeleteRequest, writer: Annotated[WriteDatabase, Depends(get_writer)],
) -> DeleteResult:
    """The founder removed one of their files. Afterwards it can be uploaded again."""
    return await service.delete_document(writer, body)
