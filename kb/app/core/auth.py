"""Request signing: only the backend, holding the shared KB_API_KEY, can call the KB.

The backend sends three headers:
    X-Timestamp: Unix time in seconds
    X-Nonce:     a new random value for every request, 16 to 64 letters, digits, - or _
                 (for example secrets.token_urlsafe(16)); a retry gets a new one too
    X-Signature: hex HMAC-SHA256(key,
                 "<timestamp>\\n<nonce>\\n<METHOD>\\n<path>\\n<sha256 of body>")
The key never travels, a signed request can't be changed (body and path are signed), it stops
working after SIGNATURE_MAX_AGE_S seconds, and it works only once: a nonce seen before is
refused, so a copied request can't be sent again (replay).
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import re
import time
from collections import OrderedDict

from fastapi import Request

log = logging.getLogger(__name__)

_NONCE = re.compile(r"^[A-Za-z0-9_-]{16,64}$")
_TRACE_ID = re.compile(r"[0-9a-f]{32}")
MAX_REMEMBERED = 100_000
"""Nonces kept at most (a few MB). Far above the backend's real rate within two minutes."""


class NotAuthorisedError(Exception):
    """Missing, stale, repeated or wrong signature. The API answers 401. ``reason`` is for the
    log only."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class ReplayGuard:
    """Created once at startup: the nonces of recent signed requests (one process). A nonce is
    kept twice as long as a signature is valid, so a copy is refused for its whole life."""

    def __init__(self, max_age_s: int) -> None:
        self._keep_s = 2 * max_age_s
        self._seen: OrderedDict[str, float] = OrderedDict()  # nonce -> forget after (monotonic)

    def first_use(self, nonce: str) -> bool:
        now = time.monotonic()
        while self._seen and next(iter(self._seen.values())) <= now:
            self._seen.popitem(last=False)  # oldest first: entries are added in time order
        if nonce in self._seen:
            return False
        if len(self._seen) >= MAX_REMEMBERED:
            self._seen.popitem(last=False)
        self._seen[nonce] = now + self._keep_s
        return True


def sign(key: str, timestamp: str, nonce: str, method: str, path: str, body: bytes) -> str:
    """The X-Signature value for one request. The backend's KB client does the same."""
    message = (f"{timestamp}\n{nonce}\n{method.upper()}\n{path}\n"
               f"{hashlib.sha256(body).hexdigest()}")
    return hmac.new(key.encode(), message.encode(), hashlib.sha256).hexdigest()


async def verify_signature(request: Request) -> None:
    """FastAPI dependency on every non-public route. Fails closed: no key set, no access."""
    settings = request.app.state.settings
    key = settings.kb_api_key.get_secret_value()
    timestamp = request.headers.get("x-timestamp", "")
    nonce = request.headers.get("x-nonce", "")
    signature = request.headers.get("x-signature", "")
    if not key:
        raise NotAuthorisedError("no_key_configured")
    if not timestamp.isdigit() or not signature or not _NONCE.match(nonce):
        raise NotAuthorisedError("missing_headers")
    if abs(time.time() - int(timestamp)) > settings.signature_max_age_s:
        raise NotAuthorisedError("stale_timestamp")
    path = request.url.path + (f"?{request.url.query}" if request.url.query else "")
    expected = sign(key, timestamp, nonce, request.method, path, await request.body())
    if not hmac.compare_digest(expected, signature):
        raise NotAuthorisedError("bad_signature")
    # Checked only after the signature is right, so nobody without the key can fill the memory.
    if not request.app.state.replay_guard.first_use(nonce):
        raise NotAuthorisedError("replayed")
    # Optional log correlation only. Public and refused requests keep their local request ID.
    traces = request.headers.getlist("x-disha-trace-id")
    if len(traces) == 1 and _TRACE_ID.fullmatch(traces[0]):
        request.state.trace_id = traces[0]
