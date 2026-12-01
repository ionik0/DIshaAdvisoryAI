"""Clerk adapter for the TokenVerifier port: checks Clerk session tokens with PyJWT.

The check needs no call to Clerk: tokens are signed with Clerk's private key and checked with
its public key (CLERK_JWT_KEY), following Clerk's "manual JWT verification" guide:
signature (RS256 only), expiry (exp), not-before (nbf), issuer (iss), and that the token was
made for our frontend (azp).
"""

from __future__ import annotations

import re

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from app.core.ports import InvalidTokenError, TokenVerifier, VerifiedToken

# Real tokens are about 1 KB. Anything far bigger is refused before any work is done on it.
MAX_TOKEN_CHARS = 4096
# Clock difference allowed between Clerk's servers and ours, in seconds.
LEEWAY_S = 5
# Clerk user IDs look like "user_2NNEqL2nrIRdJ194ndJqAHwEfxC"; the Alpha column holds 64.
_USER_ID = re.compile(r"user_[A-Za-z0-9]{1,59}")
_REQUIRED_CLAIMS = ["exp", "nbf", "iat", "iss", "sub", "azp"]


class ClerkTokenVerifier(TokenVerifier):
    """Checks Clerk session tokens for one Clerk instance and our frontend origins."""

    def __init__(self, public_key_pem: str, issuer: str, authorized_parties: list[str]) -> None:
        # A PEM pasted into a one-line env var often has "\n" written out; turn it back.
        pem = public_key_pem.replace("\\n", "\n").strip()
        key = serialization.load_pem_public_key(pem.encode())  # ValueError if it isn't a key
        if not isinstance(key, rsa.RSAPublicKey):
            raise ValueError("CLERK_JWT_KEY must be an RSA public key.")
        self._key = key
        self._issuer = issuer
        self._authorized_parties = frozenset(authorized_parties)

    def verify(self, token: str) -> VerifiedToken:
        if len(token) > MAX_TOKEN_CHARS:
            raise InvalidTokenError("too_long")
        try:
            claims = jwt.decode(
                token,
                self._key,
                algorithms=["RS256"],  # one fixed algorithm: no "none", no key confusion
                issuer=self._issuer,
                leeway=LEEWAY_S,
                options={"require": _REQUIRED_CLAIMS},
            )
        except jwt.ExpiredSignatureError as exc:
            raise InvalidTokenError("expired") from exc
        except jwt.PyJWTError as exc:
            raise InvalidTokenError(type(exc).__name__) from exc

        if claims["azp"] not in self._authorized_parties:
            raise InvalidTokenError("wrong_azp")
        user_id = claims["sub"]
        if not isinstance(user_id, str) or not _USER_ID.fullmatch(user_id):
            raise InvalidTokenError("bad_sub")
        return VerifiedToken(user_id=user_id)
