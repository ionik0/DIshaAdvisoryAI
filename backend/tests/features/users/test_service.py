"""users service and repository, with a fake Alpha database."""

from datetime import UTC, datetime

import pytest

from app.adapters.fake.database import FakeDatabase
from app.core.db import Databases
from app.features.users import service
from app.features.users.service import CurrentUser

pytestmark = pytest.mark.anyio

CREATED = datetime(2026, 12, 1, 9, 30, tzinfo=UTC)
ME = CurrentUser(user_id="user_abc")


async def test_existing_user_takes_one_query():
    alpha = FakeDatabase()
    alpha.answers.append({"user_id": "user_abc", "created_at": CREATED})

    me = await service.get_me(Databases({"alpha": alpha}), ME)

    assert (me.user_id, me.created_at) == ("user_abc", CREATED)
    assert [c.method for c in alpha.calls] == ["fetch_one"]
    assert alpha.calls[0].params == {"user_id": "user_abc"}


async def test_first_sign_in_creates_the_row():
    alpha = FakeDatabase()
    alpha.answers.extend([None, 1, {"user_id": "user_abc", "created_at": CREATED}])

    me = await service.get_me(Databases({"alpha": alpha}), ME)

    assert me.user_id == "user_abc"
    assert [c.method for c in alpha.calls] == ["fetch_one", "execute", "fetch_one"]
    insert = alpha.calls[1]
    assert insert.sql.startswith("MERGE INTO users")
    assert insert.params == {"user_id": "user_abc"}


async def test_every_query_is_keyed_by_the_signed_in_user():
    alpha = FakeDatabase()
    alpha.answers.extend([None, 1, {"user_id": "user_abc", "created_at": CREATED}])
    await service.get_me(Databases({"alpha": alpha}), ME)
    assert all(call.params == {"user_id": "user_abc"} for call in alpha.calls)
    assert all("WHERE user_id = :user_id" in c.sql or "ON (u.user_id" in c.sql for c in alpha.calls)


async def test_row_missing_after_insert_is_an_error():
    alpha = FakeDatabase()
    alpha.answers.extend([None, 1, None])
    with pytest.raises(RuntimeError):
        await service.get_me(Databases({"alpha": alpha}), ME)
