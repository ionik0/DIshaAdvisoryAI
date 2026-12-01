"""Fake TokenVerifier for tests: a fixed list of tokens and who they belong to.

    verifier = FakeTokenVerifier({"token-1": "user_abc"})
    verifier.verify("token-1")  # VerifiedToken(user_id="user_abc")
    verifier.verify("other")    # raises InvalidTokenError("unknown_token")
"""

from __future__ import annotations

from app.core.ports import InvalidTokenError, TokenVerifier, VerifiedToken


class FakeTokenVerifier(TokenVerifier):
    """Knows only the tokens it was given."""

    def __init__(self, tokens: dict[str, str]) -> None:
        self._tokens = tokens

    def verify(self, token: str) -> VerifiedToken:
        user_id = self._tokens.get(token)
        if user_id is None:
            raise InvalidTokenError("unknown_token")
        return VerifiedToken(user_id=user_id)
