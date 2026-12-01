"""The Clerk token check, with real signed tokens from a made-up test key. No network."""

import base64
import hmac
import json
import time

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa

from app.adapters.clerk.verifier import MAX_TOKEN_CHARS, ClerkTokenVerifier
from app.core.ports import InvalidTokenError
from tests.clerk_test_keys import FRONTEND, ISSUER, PUBLIC_PEM, USER_ID, make_token

verifier = ClerkTokenVerifier(PUBLIC_PEM, ISSUER, [FRONTEND])


def _reason(token: str) -> str:
    with pytest.raises(InvalidTokenError) as error:
        verifier.verify(token)
    return error.value.reason


def test_valid_token():
    assert verifier.verify(make_token()).user_id == USER_ID


def test_small_clock_difference_is_allowed():
    assert verifier.verify(make_token(nbf=int(time.time()) + 3)).user_id == USER_ID


def test_expired():
    assert _reason(make_token(exp=int(time.time()) - 60)) == "expired"


def test_not_valid_yet():
    assert _reason(make_token(nbf=int(time.time()) + 600)) == "ImmatureSignatureError"


def test_another_clerk_instance():
    assert _reason(make_token(iss="https://evil.clerk.example")) == "InvalidIssuerError"


def test_made_for_another_website():
    assert _reason(make_token(azp="https://evil.example")) == "wrong_azp"


@pytest.mark.parametrize("claim", ["exp", "nbf", "iat", "iss", "sub", "azp"])
def test_missing_claim(claim):
    assert _reason(make_token(drop=(claim,))) == "MissingRequiredClaimError"


def test_signed_with_another_key():
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    assert _reason(make_token(key=other)) == "InvalidSignatureError"


def _valid_claims() -> dict:
    return jwt.decode(make_token(), options={"verify_signature": False})


def test_unsigned_token_is_refused():
    token = jwt.encode(_valid_claims(), None, algorithm="none")
    assert _reason(token) == "InvalidAlgorithmError"


def test_public_key_used_as_shared_secret_is_refused():
    # A classic attack: sign with HS256 using the public key as if it were a password.
    # PyJWT won't make such a token, so it is built by hand here.
    def b64(data: bytes) -> bytes:
        return base64.urlsafe_b64encode(data).rstrip(b"=")

    header = b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    payload = b64(json.dumps(_valid_claims()).encode())
    signature = b64(hmac.new(PUBLIC_PEM.encode(), header + b"." + payload, "sha256").digest())
    token = (header + b"." + payload + b"." + signature).decode()
    assert _reason(token) == "InvalidAlgorithmError"


@pytest.mark.parametrize("sub", ["", "admin", "user_", "user_abc'; DROP TABLE users--", 42])
def test_strange_user_id_is_refused(sub):
    assert _reason(make_token(sub=sub)) in {"bad_sub", "InvalidSubjectError"}


@pytest.mark.parametrize("token", ["", "not-a-token", "a.b.c"])
def test_garbage(token):
    assert _reason(token) == "DecodeError"


def test_very_long_token_is_refused_before_decoding():
    assert _reason("x" * (MAX_TOKEN_CHARS + 1)) == "too_long"


def test_key_pasted_on_one_line_with_written_out_newlines():
    one_line = PUBLIC_PEM.strip().replace("\n", "\\n")
    assert ClerkTokenVerifier(one_line, ISSUER, [FRONTEND]).verify(make_token()).user_id


def test_bad_key_stops_startup():
    with pytest.raises(ValueError):
        ClerkTokenVerifier("not a key", ISSUER, [FRONTEND])


def test_non_rsa_key_stops_startup():
    ec_pem = (
        ec.generate_private_key(ec.SECP256R1())
        .public_key()
        .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
        .decode()
    )
    with pytest.raises(ValueError, match="RSA"):
        ClerkTokenVerifier(ec_pem, ISSUER, [FRONTEND])
