"""HTTP endpoints for the users feature."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.db import Databases, get_databases
from app.features.users import service
from app.features.users.models import CurrentUser, UserOut

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/me")
async def me(
    user: Annotated[CurrentUser, Depends(service.current_user)],
    databases: Annotated[Databases, Depends(get_databases)],
) -> UserOut:
    """The signed-in founder's own record. Created on the first call after sign-up."""
    return await service.get_me(databases, user)
