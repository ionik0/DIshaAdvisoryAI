"""sessions service, with fake Alpha and stage databases."""

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from app.adapters.fake.database import FakeDatabase
from app.core.db import Databases
from app.core.security import ApiError
from app.features.sessions import service
from app.features.sessions.models import MAX_ANSWER_CHARS, MAX_QUESTION_CHARS
from app.features.sessions.service import ChatRef, Role, SessionInput, SessionOut
from app.features.users.service import CurrentUser

pytestmark = pytest.mark.anyio

ME = CurrentUser(user_id="user_abc")
WHEN = datetime(2026, 12, 1, 9, 30, tzinfo=UTC)
BID, CID, MID = "b" * 32, "c" * 32, "d" * 32

BUSINESS_ROW = {
    "business_id": BID, "name": "Kulhad Co.", "industry": "food-beverage",
    "business_size": "micro", "team_size": Decimal(3), "stage": Decimal(2),
    "capital_inr": None, "users_count": None, "paying_users": None, "created_at": WHEN,
}
CHAT_ROW = {
    "chat_id": CID, "business_id": BID, "stage_db": "stage2", "title": "Pricing",
    "created_at": WHEN, "last_active_at": WHEN,
}


def _message_row(seq: int, role: str = "founder") -> dict:
    return {"message_id": f"{seq:032d}", "seq": Decimal(seq), "role": role,
            "content": f"message {seq}", "created_at": WHEN}


def _chat() -> ChatRef:
    session = SessionOut(chat_id=CID, business_id=BID, title="Pricing", created_at=WHEN,
                         last_active_at=WHEN)
    return ChatRef(chat_id=CID, business_id=BID, user_id="user_abc", stage_db="stage2",
                   session=session)


# --- start and list -------------------------------------------------------------------------


async def test_start_uses_the_business_stage_database():
    alpha = FakeDatabase()
    alpha.answers.extend([BUSINESS_ROW, {"n": Decimal(0)}])

    session = await service.start(
        Databases({"alpha": alpha}), ME, BID, SessionInput(title="Pricing"), max_per_business=5
    )

    assert session.title == "Pricing" and len(session.chat_id) == 32
    insert = alpha.calls[-1]
    assert insert.sql.startswith("INSERT INTO chats")
    assert insert.params["stage_db"] == "stage2"  # MVP business -> stage2
    assert insert.params["user_id"] == "user_abc" and insert.params["business_id"] == BID


async def test_start_on_someone_elses_business_is_404():
    alpha = FakeDatabase()  # the business lookup finds nothing
    with pytest.raises(ApiError) as error:
        await service.start(Databases({"alpha": alpha}), ME, BID, SessionInput(), 5)
    assert error.value.status == 404
    assert all(c.method != "execute" for c in alpha.calls)


async def test_session_limit():
    alpha = FakeDatabase()
    alpha.answers.extend([BUSINESS_ROW, {"n": Decimal(5)}])
    with pytest.raises(ApiError) as error:
        await service.start(Databases({"alpha": alpha}), ME, BID, SessionInput(), 5)
    assert (error.value.status, error.value.code) == (409, "session_limit")


async def test_list_for_business():
    alpha = FakeDatabase()
    alpha.answers.extend([BUSINESS_ROW, [CHAT_ROW]])
    sessions = await service.list_for_business(Databases({"alpha": alpha}), ME, BID, limit=10)
    assert [s.chat_id for s in sessions] == [CID]
    assert alpha.calls[-1].params == {"business_id": BID, "user_id": "user_abc", "limit": 10}


# --- get and read ---------------------------------------------------------------------------


async def test_get_chat_checks_owner_and_deleted_rows():
    alpha = FakeDatabase()
    alpha.answers.append(CHAT_ROW)
    chat = await service.get_chat(Databases({"alpha": alpha}), ME, CID)
    assert (chat.stage_db, chat.business_id) == ("stage2", BID)
    sql = alpha.calls[0].sql
    assert "c.user_id = :user_id" in sql
    assert "c.deleted_at IS NULL AND b.deleted_at IS NULL" in sql


async def test_someone_elses_session_is_404():
    with pytest.raises(ApiError) as error:
        await service.get_chat(Databases({"alpha": FakeDatabase()}), ME, CID)
    assert (error.value.status, error.value.code) == (404, "not_found")


async def test_a_chat_pointing_at_a_non_stage_database_is_refused():
    alpha = FakeDatabase()
    alpha.answers.append({**CHAT_ROW, "stage_db": "alpha"})
    with pytest.raises(RuntimeError):
        await service.get_chat(Databases({"alpha": alpha}), ME, CID)


async def test_read_goes_to_the_chats_stage_database_oldest_first():
    alpha, stage2, stage3 = FakeDatabase(), FakeDatabase(), FakeDatabase()
    alpha.answers.append(CHAT_ROW)
    stage2.answers.append([_message_row(3), _message_row(2, "board")])  # newest first from DB

    result = await service.read(
        Databases({"alpha": alpha, "stage2": stage2, "stage3": stage3}), ME, CID, 10**9, 50
    )

    assert [m.seq for m in result.messages] == [2, 3]
    assert stage3.calls == []
    assert stage2.calls[0].params == {
        "chat_id": CID, "business_id": BID, "before_seq": 10**9, "limit": 50
    }


async def test_old_chats_stay_in_their_stage_database():
    # The business is now Scaling (stage4), but this chat was started in MVP (stage2).
    alpha, stage2 = FakeDatabase(), FakeDatabase()
    alpha.answers.append(CHAT_ROW)
    await service.read(Databases({"alpha": alpha, "stage2": stage2}), ME, CID, 10**9, 50)
    assert len(stage2.calls) == 1


# --- add_message ----------------------------------------------------------------------------


async def test_add_message():
    alpha, stage2 = FakeDatabase(), FakeDatabase()
    stage2.answers.extend([1, _message_row(1)])

    message = await service.add_message(
        Databases({"alpha": alpha, "stage2": stage2}), _chat(), Role.FOUNDER, "How do I price?"
    )

    assert (message.seq, message.role) == (1, Role.FOUNDER)
    insert = stage2.calls[0]
    assert insert.sql.startswith("INSERT INTO messages")
    assert insert.params["business_id"] == BID and insert.params["chat_id"] == CID
    assert stage2.calls[1].params["business_id"] == BID
    assert alpha.calls[0].sql.startswith("UPDATE chats SET last_active_at")
    assert alpha.calls[0].params == {"chat_id": CID, "user_id": "user_abc"}


@pytest.mark.parametrize(
    ("role", "content"),
    [
        (Role.FOUNDER, ""),
        (Role.FOUNDER, "   "),
        (Role.FOUNDER, "x" * (MAX_QUESTION_CHARS + 1)),
        (Role.BOARD, "x" * (MAX_ANSWER_CHARS + 1)),
    ],
)
async def test_add_message_refuses_empty_or_too_long(role, content):
    stage2 = FakeDatabase()
    with pytest.raises(ValueError):
        await service.add_message(Databases({"stage2": stage2}), _chat(), role, content)
    assert stage2.calls == []


async def test_longest_allowed_messages_are_stored():
    alpha, stage2 = FakeDatabase(), FakeDatabase()
    stage2.answers.extend([1, _message_row(1), 1, _message_row(2, "board")])
    dbs = Databases({"alpha": alpha, "stage2": stage2})
    await service.add_message(dbs, _chat(), Role.FOUNDER, "q" * MAX_QUESTION_CHARS)
    await service.add_message(dbs, _chat(), Role.BOARD, "a" * MAX_ANSWER_CHARS)


async def test_message_missing_after_insert_is_an_error():
    stage2 = FakeDatabase()
    stage2.answers.extend([1, None])
    with pytest.raises(RuntimeError):
        await service.add_message(
            Databases({"alpha": FakeDatabase(), "stage2": stage2}), _chat(), Role.FOUNDER, "Hi"
        )
