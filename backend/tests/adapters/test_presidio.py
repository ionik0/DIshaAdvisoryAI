"""The Presidio redactor with the real spaCy model (runs on this PC; no network).

The details below are made up. Loading the model takes a few seconds, once for this file.
"""

import pytest

from app.adapters.presidio.redactor import PresidioRedactor

pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module")
def redactor() -> PresidioRedactor:
    return PresidioRedactor()


@pytest.mark.parametrize(
    ("secret", "tag"),
    [
        ("asha.rao@example.com", "<EMAIL_ADDRESS>"),
        ("+91 98450 12345", "<PHONE_NUMBER>"),
        ("ABCPE1234F", "<IN_PAN>"),  # 4th letter P: a person's PAN
        ("asha.rao@okaxis", "<UPI_ID>"),
        ("HDFC0001234", "<IN_IFSC>"),
        ("29ABCDE1234F1Z5", "<IN_GSTIN>"),
    ],
)
async def test_ids_and_contact_details_are_removed(redactor, secret, tag):
    text = f"My details: {secret}. Please help with pricing."
    result = await redactor.redact(text)
    assert secret not in result
    assert tag in result


async def test_names_are_removed(redactor):
    result = await redactor.redact("Hi, I am Asha Rao and my co-founder is Vikram Mehta.")
    assert "Asha" not in result and "Vikram" not in result
    assert "<PERSON>" in result


async def test_business_facts_are_kept(redactor):
    text = "We sell kulhad chai in Bengaluru for Rs 40 a cup and spend Rs 60,000 a month."
    result = await redactor.redact(text)
    assert "Bengaluru" in result and "60,000" in result and "kulhad chai" in result


async def test_empty_text_is_returned_as_is(redactor):
    assert await redactor.redact("   ") == "   "
