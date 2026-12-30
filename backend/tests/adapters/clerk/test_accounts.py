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


# --- reading accounts for the admin dashboard --------------------------------------------------


def _user(user_id=USER, **change):
    item = {
        "id": user_id,
        "first_name": "Asha",
        "last_name": "SAMPLE",
        "primary_email_address_id": "idn_2",
        "email_addresses": [
            {"id": "idn_1", "email_address": "old@example.com"},
            {"id": "idn_2", "email_address": "asha@example.com"},
        ],
        "created_at": 1_766_000_000_000,  # milliseconds
    }
    return {**item, **change}


async def test_find_sends_the_search_in_the_query_string_and_reads_users(monkeypatch):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json=[_user()])

    directory, _ = _directory(handler, monkeypatch)
    [account] = await directory.find_accounts("asha@example.com", 21, 40)
    request = seen[0]
    assert (request.method, request.url.path) == ("GET", "/v1/users")
    assert request.url.params["query"] == "asha@example.com"
    assert (request.url.params["limit"], request.url.params["offset"]) == ("21", "40")
    assert request.url.params["order_by"] == "-created_at"
    assert (account.user_id, account.name, account.email) == (USER, "Asha SAMPLE",
                                                              "asha@example.com")
    assert account.signed_up_at.year == 2025


async def test_find_without_a_query_lists_everyone(monkeypatch):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json=[])

    directory, _ = _directory(handler, monkeypatch)
    assert await directory.find_accounts(None, 21, 0) == []
    assert "query" not in seen[0].url.params


async def test_get_sends_each_id_and_checks_them_first(monkeypatch):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json=[_user()])

    directory, _ = _directory(handler, monkeypatch)
    await directory.get_accounts([USER, "user_other1"])
    assert seen[0].url.params.get_list("user_id") == [USER, "user_other1"]
    with pytest.raises(ValueError):
        await directory.get_accounts(["../users"])
    with pytest.raises(ValueError):
        await directory.get_accounts([USER] * 101)
    assert len(seen) == 1  # bad IDs never reach Clerk
    assert await directory.get_accounts([]) == []


async def test_odd_replies_are_cleaned_or_left_out(monkeypatch):
    reply = [
        _user(first_name="Asha\u0000\n", last_name=None, email_addresses=[{"id": "idn_9"}],
              created_at="soon"),
        _user(user_id="not-a-clerk-id"),
        "just text",
        _user(user_id="user_long1", first_name="x" * 500),
    ]
    directory, _ = _directory(lambda request: httpx.Response(200, json=reply), monkeypatch)
    first, second = await directory.find_accounts(None, 10, 0)
    assert (first.name, first.email, first.signed_up_at) == ("Asha", None, None)
    assert second.name == "x" * 100 + " SAMPLE"  # each name part is cut to 100 characters


async def test_more_users_than_asked_are_cut(monkeypatch):
    reply = [_user(user_id=f"user_n{i}") for i in range(5)]
    directory, _ = _directory(lambda request: httpx.Response(200, json=reply), monkeypatch)
    assert len(await directory.find_accounts(None, 2, 0)) == 2


@pytest.mark.parametrize("response", [
    httpx.Response(200, json={"data": []}),  # not a list
    httpx.Response(200, text="<html>"),
    httpx.Response(401),
    httpx.Response(422, json={"errors": []}),
])
async def test_a_bad_reply_is_an_account_error(monkeypatch, response):
    directory, _ = _directory(lambda request: response, monkeypatch)
    with pytest.raises(AccountDirectoryError):
        await directory.find_accounts(None, 10, 0)


async def test_reading_is_retried_when_clerk_is_busy(monkeypatch):
    replies = [httpx.Response(503), httpx.Response(200, json=[_user()])]
    directory, sleeps = _directory(lambda request: replies.pop(0), monkeypatch)
    assert len(await directory.find_accounts(None, 10, 0)) == 1
    assert sleeps == [1.0]
