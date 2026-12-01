"""The users feature's public entry point (other features call only this file).

``current_user`` is the FastAPI dependency that makes an endpoint require sign-in, like
Spring Security's authenticated user. app/main.py puts it on every router except /api/health,
so endpoints are protected by default (CLAUDE.md rule 23).
"""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.db import Databases
from app.core.ports import InvalidTokenError, TokenVerifier
from app.core.security import NotSignedInError
from app.features.users import repository
from app.features.users.models import CurrentUser, UserOut

__all__ = ["CurrentUser", "UserOut", "current_user", "get_me"]

# Reads "Authorization: Bearer <token>". It also adds the Authorize button to the /docs page.
_bearer = HTTPBearer(auto_error=False, description="Clerk session token")


async def current_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> CurrentUser:
    """The signed-in founder. Raises NotSignedInError (401) without a valid token."""
    verifier: TokenVerifier | None = request.app.state.token_verifier
    if verifier is None:
        raise NotSignedInError("sign_in_not_set_up")
    if credentials is None:
        raise NotSignedInError("no_token")
    try:
        verified = verifier.verify(credentials.credentials)
    except InvalidTokenError as exc:
        raise NotSignedInError(exc.reason) from exc
    return CurrentUser(user_id=verified.user_id)


async def get_me(databases: Databases, user: CurrentUser) -> UserOut:
    """The founder's own record, created on first sign-in."""
    row = await repository.get_or_create(databases.get("alpha"), user.user_id)
    return UserOut(user_id=row["user_id"], created_at=row["created_at"])
