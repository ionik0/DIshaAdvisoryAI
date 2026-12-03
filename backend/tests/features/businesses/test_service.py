"""businesses service, with a fake Alpha database."""

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from app.adapters.fake.database import FakeDatabase
from app.core.db import Databases
from app.core.security import ApiError
from app.features.businesses import service
from app.features.businesses.config import FORM_OPTIONS, INDUSTRY_LABELS, SIZE_LABELS
from app.features.businesses.models import BusinessSize, Industry
from app.features.businesses.service import BusinessInput
from app.features.users.service import CurrentUser

pytestmark = pytest.mark.anyio

ME = CurrentUser(user_id="user_abc")
WHEN = datetime(2026, 12, 1, 9, 30, tzinfo=UTC)
BID = "a" * 32


def _input(**changes) -> BusinessInput:
    values = {
        "name": "Kulhad Co.",
        "industry": "food-beverage",
        "size": "micro",
        "team_size": 3,
        **changes,
    }
    return BusinessInput(**values)


def _row(**changes) -> dict:
    # What Oracle returns: NUMBER columns arrive as Decimal.
    return {
        "business_id": BID,
        "name": "Kulhad Co.",
        "industry": "food-beverage",
        "business_size": "micro",
        "team_size": Decimal(3),
        "capital_inr": Decimal(500000),
        "users_count": None,
        "paying_users": Decimal(40),
        "created_at": WHEN,
        **changes,
    }


# --- form options ----------------------------------------------------------------------------


def test_every_industry_and_size_has_a_label():
    assert set(INDUSTRY_LABELS) == set(Industry)
    assert set(SIZE_LABELS) == set(BusinessSize)
    assert [o.value for o in FORM_OPTIONS.industries] == [i.value for i in Industry]


# --- create ---------------------------------------------------------------------------------


async def test_create():
    alpha = FakeDatabase()
    alpha.answers.append({"n": Decimal(0)})  # count

    business = await service.create(Databases({"alpha": alpha}), ME, _input(), max_per_user=20)

    assert len(business.business_id) == 32
    assert business.name == "Kulhad Co."
    insert = alpha.calls[1]
    assert insert.sql.startswith("INSERT INTO businesses")
    assert insert.params["user_id"] == "user_abc"
    assert "stage" not in " ".join(insert.params)
    assert insert.params["business_size"] == "micro"
    assert insert.params["created_at"] == business.created_at


async def test_limit_per_founder():
    alpha = FakeDatabase()
    alpha.answers.append({"n": Decimal(20)})
    with pytest.raises(ApiError) as error:
        await service.create(Databases({"alpha": alpha}), ME, _input(), max_per_user=20)
    assert (error.value.status, error.value.code) == (409, "business_limit")
    assert [c.method for c in alpha.calls] == ["fetch_one"]  # nothing written


# --- read -----------------------------------------------------------------------------------


async def test_list_mine():
    alpha = FakeDatabase()
    alpha.answers.append([_row(), _row(business_id="b" * 32, name="Chai Labs")])

    businesses = await service.list_mine(Databases({"alpha": alpha}), ME, limit=20)

    assert [b.name for b in businesses] == ["Kulhad Co.", "Chai Labs"]
    assert businesses[0].capital_inr == 500000 and businesses[0].users is None
    assert alpha.calls[0].params == {"user_id": "user_abc", "limit": 20}


async def test_get_own_business():
    alpha = FakeDatabase()
    alpha.answers.append(_row())
    business = await service.get(Databases({"alpha": alpha}), ME, BID)
    assert business.name == "Kulhad Co."
    assert alpha.calls[0].params == {"business_id": BID, "user_id": "user_abc"}


async def test_someone_elses_business_is_not_found():
    alpha = FakeDatabase()  # the owner filter finds nothing
    with pytest.raises(ApiError) as error:
        await service.get(Databases({"alpha": alpha}), ME, BID)
    assert (error.value.status, error.value.code) == (404, "not_found")


async def test_every_query_filters_by_owner_and_skips_deleted():
    alpha = FakeDatabase()
    alpha.answers.extend([{"n": Decimal(0)}, 1, [], None])
    dbs = Databases({"alpha": alpha})
    await service.create(dbs, ME, _input(), max_per_user=20)
    await service.list_mine(dbs, ME, limit=20)
    with pytest.raises(ApiError):
        await service.get(dbs, ME, BID)
    for call in alpha.calls:
        assert call.params["user_id"] == "user_abc"
        if call.method != "execute":
            assert "user_id = :user_id" in call.sql and "deleted_at IS NULL" in call.sql
