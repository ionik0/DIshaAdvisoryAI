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
from app.features.stages.service import StageId, stage_db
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
        "stage": 2,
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
        "stage": Decimal(2),
        "capital_inr": Decimal(500000),
        "users_count": None,
        "paying_users": Decimal(40),
        "created_at": WHEN,
        **changes,
    }


# --- options and stage routing --------------------------------------------------------------


def test_every_industry_and_size_has_a_label():
    assert set(INDUSTRY_LABELS) == set(Industry)
    assert set(SIZE_LABELS) == set(BusinessSize)
    assert [o.value for o in FORM_OPTIONS.industries] == [i.value for i in Industry]


def test_each_stage_has_its_own_database():
    assert [stage_db(s) for s in StageId] == ["stage1", "stage2", "stage3", "stage4"]


# --- create ---------------------------------------------------------------------------------


async def test_create():
    alpha = FakeDatabase()
    alpha.answers.append({"n": Decimal(0)})  # count

    created = await service.create(Databases({"alpha": alpha}), ME, _input(), max_per_user=20)

    business = created.business
    assert len(business.business_id) == 32
    assert (business.stage, business.stage_name) == (StageId.MVP, "MVP / Validation")
    insert = alpha.calls[1]
    assert insert.sql.startswith("INSERT INTO businesses")
    assert insert.params["user_id"] == "user_abc"
    assert insert.params["stage_db"] == "stage2"
    assert insert.params["business_size"] == "micro"
    assert insert.params["created_at"] == business.created_at


async def test_numbers_that_dont_fit_warn_but_still_create():
    alpha = FakeDatabase()
    alpha.answers.append({"n": Decimal(0)})
    data = _input(stage=1, team_size=40, capital_inr=50_000_000)

    created = await service.create(Databases({"alpha": alpha}), ME, data, max_per_user=20)

    assert {w.field for w in created.warnings} == {"team_size", "capital_inr"}
    assert alpha.calls[1].sql.startswith("INSERT")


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
    alpha.answers.append([_row(), _row(business_id="b" * 32, stage=Decimal(4))])

    businesses = await service.list_mine(Databases({"alpha": alpha}), ME, limit=20)

    assert [b.stage_name for b in businesses] == ["MVP / Validation", "Scaling"]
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
