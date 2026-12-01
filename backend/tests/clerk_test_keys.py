"""A made-up Clerk instance for tests: a fresh RSA key pair made at test start, never real keys.

Tests sign their own session tokens with it, so the real token check runs with no Clerk and
no network. conftest.py puts the public key into CLERK_JWT_KEY.
"""

import time

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

ISSUER = "https://clerk.test.example"
FRONTEND = "https://app.test.example"
USER_ID = "user_test123"

_private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PUBLIC_PEM = (
    _private_key.public_key()
    .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    .decode()
)


def make_token(key=None, algorithm: str = "RS256", drop: tuple[str, ...] = (), **claims) -> str:
    """A session token like Clerk's. Override claims, or drop some, to make bad ones."""
    now = int(time.time())
    body = {
        "sub": USER_ID,
        "iss": ISSUER,
        "azp": FRONTEND,
        "sid": "sess_test",
        "iat": now,
        "nbf": now,
        "exp": now + 3600,
        **claims,
    }
    for name in drop:
        body.pop(name)
    return jwt.encode(body, key if key is not None else _private_key, algorithm=algorithm)


def auth_header(**claims) -> dict[str, str]:
    """An Authorization header with a valid test token."""
    return {"Authorization": f"Bearer {make_token(**claims)}"}
