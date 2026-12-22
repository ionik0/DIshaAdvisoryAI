"""Alert emails: the documented Brevo call, and no key or address in any error."""

import json

import httpx
import pytest
from pydantic import SecretStr

from app.adapters.brevo.client import URL, BrevoMailer, open_mailer
from app.core.config import Settings
from app.core.ports import MailError

pytestmark = pytest.mark.anyio


def mailer(handler) -> BrevoMailer:
    return BrevoMailer(SecretStr("KEY123"), SecretStr("from@example.org"),
                       SecretStr("owner@example.org"), transport=httpx.MockTransport(handler))


async def test_the_documented_call_is_made() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(201, json={"messageId": "1"})

    await mailer(handler).send("subject", "text")
    [request] = seen
    body = json.loads(request.content)
    assert str(request.url) == URL and request.headers["api-key"] == "KEY123"
    assert body["to"] == [{"email": "owner@example.org"}] and body["textContent"] == "text"
    assert body["sender"]["email"] == "from@example.org"


async def test_errors_hold_no_key_or_address() -> None:
    def refused(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, text="bad KEY123 for owner@example.org")

    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("KEY123")

    for handler, expected in ((refused, "status 401"), (down, "ConnectError")):
        with pytest.raises(MailError) as error:
            await mailer(handler).send("s", "t")
        assert str(error.value) == expected


async def test_one_retry_after_a_server_error() -> None:
    answers = iter([httpx.Response(503), httpx.Response(202)])
    await mailer(lambda request: next(answers)).send("s", "t")


def test_alerts_are_all_set_up_or_not_at_all() -> None:
    def settings(**values: str) -> Settings:
        base = {"brevo_api_key": "", "alert_email_from": "", "alert_email_to": ""}
        return Settings(_env_file=None, app_env="development", **{**base, **values})

    assert open_mailer(settings()) is None
    with pytest.raises(MailError, match="ALERT_EMAIL_TO"):
        open_mailer(settings(brevo_api_key="k", alert_email_from="a@example.org"))
    assert open_mailer(settings(brevo_api_key="k", alert_email_from="a@example.org",
                                alert_email_to="b@example.org")) is not None
