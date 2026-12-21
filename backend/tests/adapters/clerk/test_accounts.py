"""The Clerk account adapter against httpx's mock transport: no network, no real key."""

import httpx
import pytest

from app.adapters.clerk import accounts as accounts_module
from app.adapters.clerk.accounts import ClerkAccountDirectory
from app.core.ports import AccountDirectoryError

pytestmark = pytest.mark.anyio

USER = "user_2NNEqL2nrIRdJ194ndJqAHwEfxC"


def _directory(handler, monkeypatch, retries=2):
    sleeps = []

    async def no_sleep(seconds):
        sleeps.append(seconds)

    monkeypatch.setattr(accounts_module.asyncio, "sleep", no_sleep)
    client = httpx.AsyncClient(
        transport=httpx.MockTransport(handler),
        base_url="https://api.clerk.test/v1",
        headers={"Authorization": "Bearer sk_test_x"},
    )
    directory = ClerkAccountDirectory("sk_test_x", "https://api.clerk.test/v1", 5, retries, client)
    return directory, sleeps


async def test_delete_sends_one_delete_with_the_secret_key(monkeypatch):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"deleted": True})

    directory, _ = _directory(handler, monkeypatch)
    await directory.delete_account(USER)
    assert len(seen) == 1
    assert (seen[0].method, seen[0].url.path) == ("DELETE", f"/v1/users/{USER}")
    assert seen[0].headers["authorization"] == "Bearer sk_test_x"


async def test_an_account_already_gone_counts_as_deleted(monkeypatch):
    directory, _ = _directory(lambda request: httpx.Response(404), monkeypatch)
    await directory.delete_account(USER)


@pytest.mark.parametrize("status", [429, 500, 503])
async def test_busy_is_retried_then_reported(monkeypatch, status):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(status)

    directory, sleeps = _directory(handler, monkeypatch, retries=2)
    with pytest.raises(AccountDirectoryError):
        await directory.delete_account(USER)
    assert len(calls) == 3 and len(sleeps) == 2


async def test_busy_then_ok_succeeds(monkeypatch):
    answers = [httpx.Response(503), httpx.Response(200)]
    directory, _ = _directory(lambda request: answers.pop(0), monkeypatch)
    await directory.delete_account(USER)


@pytest.mark.parametrize("status", [400, 401, 403, 422])
async def test_other_errors_are_not_retried(monkeypatch, status):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(status)

    directory, _ = _directory(handler, monkeypatch)
    with pytest.raises(AccountDirectoryError):
        await directory.delete_account(USER)
    assert len(calls) == 1


async def test_network_errors_are_retried_then_reported(monkeypatch):
    def handler(request):
        raise httpx.ConnectError("down")

    directory, sleeps = _directory(handler, monkeypatch, retries=1)
    with pytest.raises(AccountDirectoryError):
        await directory.delete_account(USER)
    assert len(sleeps) == 1


@pytest.mark.parametrize(
    "user_id", ["", "user_", "../users", "user_abc/../../x", "user_abc?x=1", "admin", "user_ab cd"]
)
async def test_anything_but_a_clerk_id_never_reaches_the_url(monkeypatch, user_id):
    calls = []
    directory, _ = _directory(lambda request: calls.append(request), monkeypatch)
    with pytest.raises(ValueError):
        await directory.delete_account(user_id)
    assert calls == []


def test_only_https():
    with pytest.raises(ValueError):
        ClerkAccountDirectory("sk_test_x", "http://api.clerk.com/v1", 5, 2)
