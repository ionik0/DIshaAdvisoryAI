"""consent service, with a fake Alpha database."""

from datetime import UTC, datetime

import pytest

from app.adapters.fake.database import FakeDatabase
from app.core.db import Databases
from app.core.security import ApiError
from app.features.consent import service
from app.features.consent.config import CONSENT_VERSION, NOTICE
from app.features.consent.service import ConsentInput
from app.features.users.service import CurrentUser

pytestmark = pytest.mark.anyio

ME = CurrentUser(user_id="user_abc")
WHEN = datetime(2026, 12, 1, 9, 30, tzinfo=UTC)
USER_ROW = {"user_id": "user_abc", "created_at": WHEN}


def _choice(**changes) -> ConsentInput:
    values = {
        "version": CONSENT_VERSION,
        "accept_storage": True,
        "accept_disclaimer": True,
        "anonymised_use": False,
        **changes,
    }
    return ConsentInput(**values)


def test_wording_is_marked_draft_until_disha_approves_it():
    assert NOTICE.draft is True
    assert NOTICE.version == CONSENT_VERSION


async def test_status_before_any_choice():
    status = await service.get_status(Databases({"alpha": FakeDatabase()}), ME)
    assert (status.accepted, status.anonymised_use, status.accepted_at) == (False, False, None)
    assert status.notice == NOTICE


async def test_status_after_accepting():
    alpha = FakeDatabase()
    alpha.answers.append({"version": CONSENT_VERSION, "anonymised_use": True, "created_at": WHEN})
    status = await service.get_status(Databases({"alpha": alpha}), ME)
    assert (status.accepted, status.anonymised_use, status.accepted_at) == (True, True, WHEN)
    assert alpha.calls[0].params == {"user_id": "user_abc"}


async def test_older_text_counts_as_not_accepted():
    alpha = FakeDatabase()
    alpha.answers.append({"version": "2020-01-01", "anonymised_use": False, "created_at": WHEN})
    status = await service.get_status(Databases({"alpha": alpha}), ME)
    assert status.accepted is False


async def test_record_adds_a_row_for_the_signed_in_user():
    alpha = FakeDatabase()
    alpha.answers.append(USER_ROW)  # users.get_me finds the user row

    status = await service.record(Databases({"alpha": alpha}), ME, _choice(anonymised_use=True))

    assert status.accepted and status.anonymised_use
    insert = alpha.calls[-1]
    assert insert.sql.startswith("INSERT INTO consent_records")
    assert insert.params["user_id"] == "user_abc"
    assert insert.params["version"] == CONSENT_VERSION
    assert insert.params["anonymised_use"] is True
    assert len(insert.params["record_id"]) == 32


async def test_record_refuses_an_older_text():
    alpha = FakeDatabase()
    with pytest.raises(ApiError) as error:
        await service.record(Databases({"alpha": alpha}), ME, _choice(version="2020-01-01"))
    assert (error.value.status, error.value.code) == (409, "consent_outdated")
    assert alpha.calls == []


async def test_history_is_never_changed():
    alpha = FakeDatabase()
    alpha.answers.extend([USER_ROW, 1, USER_ROW, 1])
    await service.record(Databases({"alpha": alpha}), ME, _choice(anonymised_use=True))
    await service.record(Databases({"alpha": alpha}), ME, _choice(anonymised_use=False))
    writes = [c.sql.split()[0] for c in alpha.calls if c.method == "execute"]
    assert writes == ["INSERT", "INSERT"]
