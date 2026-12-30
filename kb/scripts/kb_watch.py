"""Emails the owner when the KB stops answering, and again when it is back:

    python scripts/kb_watch.py http://kb:8100

Runs all the time next to the KB (the `watch` service in deploy/compose.kb.yml). Every two minutes
it calls the signed GET /ready, which answers 200 only when the models are loaded and the database
answers. After three failures in a row (about 5 minutes, longer than a normal restart takes) it
sends one email, then nothing more until the KB is back. An email that could not be sent is tried
again at the next check. Uses the same Brevo settings as the daily job; needs KB_API_KEY.
"""

from __future__ import annotations

import argparse
import asyncio
import secrets
import sys
import time
from pathlib import Path

import httpx

KB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KB))

from app.adapters.brevo.client import open_mailer  # noqa: E402
from app.core.auth import sign  # noqa: E402
from app.core.config import Settings  # noqa: E402
from app.core.ports import Mailer  # noqa: E402
from scripts import alerts  # noqa: E402

EVERY_S = 120
TIMEOUT_S = 20.0  # longer than one database call may take
FAILURES = 3
PATH = "/ready"


async def problem(client: httpx.AsyncClient, key: str) -> str | None:
    """None when the KB is ready, else a short reason with no address or key in it."""
    timestamp, nonce = str(int(time.time())), secrets.token_urlsafe(16)
    headers = {"X-Timestamp": timestamp, "X-Nonce": nonce,
               "X-Signature": sign(key, timestamp, nonce, "GET", PATH, b"")}
    try:
        response = await client.get(PATH, headers=headers)
    except httpx.HTTPError as exc:
        return f"no answer ({type(exc).__name__})"
    if response.status_code == 200:
        return None
    if response.status_code == 503:
        return "running, but its database or models are not available (status 503)"
    return f"status {response.status_code}"


class Watcher:
    """Remembers how many checks failed in a row and whether the owner was told."""

    def __init__(self, mailer: Mailer | None) -> None:
        self._mailer = mailer
        self._failures = 0
        self._told = False

    async def saw(self, reason: str | None) -> None:
        """One check's result: None means the KB is fine."""
        if reason is not None:
            self._failures += 1
            print(f"kb: not ready: {reason}", flush=True)
            if self._failures >= FAILURES and not self._told:
                self._told = await alerts.send(
                    self._mailer, "the KB is DOWN",
                    f"The knowledge base failed {self._failures} checks in a row: {reason}.\n\n"
                    "Until it is back, the board works without KB sources, and quick answers and "
                    "file uploads fail. Forward this to the developer. You will get one more email "
                    "when it works again.")
            return
        if self._told:
            minutes = self._failures * EVERY_S // 60
            back = await alerts.send(self._mailer, "the KB is back",
                                     f"It works again after about {minutes} minutes.")
            if not back:
                return  # told again at the next check
        self._failures, self._told = 0, False


async def main(url: str) -> None:
    settings = Settings()
    key = settings.kb_api_key.get_secret_value()
    watcher = Watcher(open_mailer(settings))
    async with httpx.AsyncClient(base_url=url, timeout=TIMEOUT_S,
                                 follow_redirects=False) as client:
        while True:
            await watcher.saw(await problem(client, key))
            await asyncio.sleep(EVERY_S)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("url", help="the KB's address, e.g. http://kb:8100")
    asyncio.run(main(parser.parse_args().url))
