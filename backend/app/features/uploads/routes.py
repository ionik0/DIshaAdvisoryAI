"""/api/businesses/{business_id}/documents: a founder's own files for one business. Needs sign-in
and consent; the business must be the founder's (else 404). Uploading needs a paid plan."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Path, Response

from app.core.counters import get_counters
from app.core.db import Databases, get_databases
from app.core.ports import Counters, KnowledgeBase
from app.features.billing.service import ActivePlan, active_plan
from app.features.consent.service import require_consent
from app.features.knowledge.service import get_knowledge
from app.features.uploads import service
from app.features.uploads.models import DocumentOut, DocumentsOut, UploadInput
from app.features.users.service import CurrentUser

router = APIRouter(prefix="/businesses/{business_id}/documents", tags=["uploads"])

BusinessId = Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")]
# A UUID4 with dashes, lower case, as this API creates them.
DocumentId = Annotated[
    str, Path(pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
]


@router.get("")
async def list_documents(
    business_id: BusinessId,
    user: Annotated[CurrentUser, Depends(require_consent)],
    databases: Annotated[Databases, Depends(get_databases)],
    active: Annotated[ActivePlan, Depends(active_plan)],
) -> DocumentsOut:
    """The business's files, newest first (at most 50), and whether your plan may upload."""
    return await service.documents_of(databases, user, active, business_id)


@router.post("", status_code=202)
async def upload_document(
    business_id: BusinessId,
    data: UploadInput,
    background: BackgroundTasks,
    user: Annotated[CurrentUser, Depends(require_consent)],
    databases: Annotated[Databases, Depends(get_databases)],
    counters: Annotated[Counters, Depends(get_counters)],
    kb: Annotated[KnowledgeBase | None, Depends(get_knowledge)],
    active: Annotated[ActivePlan, Depends(active_plan)],
) -> DocumentOut:
    """Upload one file (base64, at most 10 MB). The reply comes at once with status "reading";
    ask the list again to see when it is loaded. 403 on the Free plan, 409 at 20 files, 429 after
    10 uploads today, 503 when uploads are not available."""
    out, job = await service.upload(databases, counters, kb, user, active, business_id, data)
    if kb is not None:  # always true here: upload() refuses with 503 when there is no KB
        background.add_task(service.read_document, databases, counters, kb, job)
    return out


# POST, like the other delete actions here (privacy, autopay), so CORS stays GET and POST only.
@router.post("/{document_id}/delete", status_code=204)
async def remove_document(
    business_id: BusinessId,
    document_id: DocumentId,
    user: Annotated[CurrentUser, Depends(require_consent)],
    databases: Annotated[Databases, Depends(get_databases)],
    kb: Annotated[KnowledgeBase | None, Depends(get_knowledge)],
) -> Response:
    """Delete one of your files for good: its passages in the knowledge base, then its record.
    409 while it is still being read."""
    await service.remove(databases, kb, user, business_id, document_id)
    return Response(status_code=204)
