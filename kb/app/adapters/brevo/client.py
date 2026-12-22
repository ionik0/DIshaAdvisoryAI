"""Brevo adapter for the Mailer port: plain-text alert emails to one fixed address (ANSWERS 124).

HTTPS, a timeout, one retry at most. The key and the addresses never appear in an error. Free
plan: 300 emails a day; the KB sends a few a month.
"""

from __future__ import annotations

import httpx
from pydantic import SecretStr

from app.core.config import Settings
from app.core.ports import Mailer, MailError

URL = "https://api.brevo.com/v3/smtp/email"
MAX_TEXT = 20_000  # characters; an alert is a page at most


class BrevoMailer(Mailer):
    def __init__(self, key: SecretStr, sender: SecretStr, to: SecretStr,
                 transport: httpx.AsyncBaseTransport | None = None) -> None:
        """transport is for tests only (httpx.MockTransport); real calls use the network."""
        self._key, self._sender, self._to = key, sender, to
        self._transport = transport

    async def send(self, subject: str, text: str) -> None:
        body = {
            "sender": {"name": "Disha KB", "email": self._sender.get_secret_value()},
            "to": [{"email": self._to.get_secret_value()}],
            "subject": subject,
            "textContent": text[:MAX_TEXT],
        }
        headers = {"api-key": self._key.get_secret_value()}
        async with httpx.AsyncClient(timeout=15.0, follow_redirects=False,
                                     transport=self._transport) as client:
            for attempt in (1, 2):  # one retry at most, for network errors and 5xx
                try:
                    response = await client.post(URL, json=body, headers=headers)
                except httpx.TransportError as exc:
                    if attempt == 2:
                        raise MailError(type(exc).__name__) from None
                    continue
                if response.status_code < 500 or attempt == 2:
                    break
        if not response.is_success:
            raise MailError(f"status {response.status_code}")


def open_mailer(settings: Settings) -> BrevoMailer | None:
    """None when alerts are not set up. A half-filled setup is an error, so a missing address is
    noticed at once and not on the day an alert is needed."""
    parts = (settings.brevo_api_key, settings.alert_email_from, settings.alert_email_to)
    filled = [bool(part.get_secret_value().strip()) for part in parts]
    if not any(filled):
        return None
    if not all(filled):
        raise MailError("set all of BREVO_API_KEY, ALERT_EMAIL_FROM and ALERT_EMAIL_TO")
    return BrevoMailer(*parts)
