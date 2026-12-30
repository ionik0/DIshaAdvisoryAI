"""The watcher: one email when the KB stops, one when it is back, none for a short restart."""

import httpx
import pytest

from app.adapters.fake.mailer import FakeMailer
from app.core.ports import MailError
from scripts import kb_watch
from tests.conftest import TEST_KEY

pytestmark = pytest.mark.anyio
DOWN = "status 500"


async def subjects(*checks: str | None, mailer: FakeMailer | None = None) -> list[str]:
    mailer = mailer or FakeMailer()
    watcher = kb_watch.Watcher(mailer)
    for reason in checks:
        await watcher.saw(reason)
    return [subject.removeprefix("Disha KB: ") for subject, _ in mailer.sent]


async def test_one_email_down_and_one_back() -> None:
    assert await subjects(*[DOWN] * 10, None, None) == ["the KB is DOWN", "the KB is back"]


async def test_a_normal_restart_sends_nothing() -> None:
    assert await subjects(None, DOWN, DOWN, None, DOWN, DOWN, None) == []


async def test_a_second_outage_is_reported_again() -> None:
    down = [DOWN] * kb_watch.FAILURES
    assert await subjects(*down, None, *down) == [
        "the KB is DOWN", "the KB is back", "the KB is DOWN"]


async def test_an_unsent_email_is_tried_again() -> None:
    mailer = FakeMailer(fail=MailError("status 500"))
    watcher = kb_watch.Watcher(mailer)
    for _ in range(kb_watch.FAILURES):
        await watcher.saw(DOWN)
    mailer._fail = None
    await watcher.saw(DOWN)
    assert len(mailer.sent) == 1


@pytest.mark.parametrize(("answer", "expected"), [
    (200, None), (500, "status 500"), (401, "status 401"),
    (503, "running, but its database or models are not available (status 503)"),
    (httpx.ConnectError("http://10.0.0.5 refused"), "no answer (ConnectError)"),
])
async def test_what_each_answer_means(answer, expected) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/ready" and request.headers["x-signature"]
        if isinstance(answer, Exception):
            raise answer
        return httpx.Response(answer)

    async with httpx.AsyncClient(base_url="http://kb:8100",
                                 transport=httpx.MockTransport(handler)) as client:
        assert await kb_watch.problem(client, TEST_KEY) == expected


async def test_the_real_api_accepts_the_watchers_signature(client) -> None:
    """Signed as the KB checks it: 503 (no database in tests), not 401."""
    transport = httpx.ASGITransport(app=client.app)
    async with httpx.AsyncClient(base_url="http://kb:8100", transport=transport) as http:
        reason = await kb_watch.problem(http, TEST_KEY)
    assert "503" in reason
