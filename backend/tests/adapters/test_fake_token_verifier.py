import pytest

from app.adapters.fake.token_verifier import FakeTokenVerifier
from app.core.ports import InvalidTokenError


def test_known_and_unknown_tokens():
    verifier = FakeTokenVerifier({"token-1": "user_abc"})
    assert verifier.verify("token-1").user_id == "user_abc"
    with pytest.raises(InvalidTokenError, match="unknown_token"):
        verifier.verify("other")
