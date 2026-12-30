"""Make a branch (feature 6): a new session that starts with the messages up to one answer.
Fakes only: no real database."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.adapters.fake.database import FakeDatabase
from app.core.config import Settings
from app.core.db import Databases, get_databases
from app.core.security import ApiError
from app.features.consent.config import CONSENT_VERSION
from app.features.sessions.service import ChatRef, SessionOut
from app.features.users.service import CurrentUser
from app.features.verdicts import service
from app.main import create_app
from tests.clerk_test_keys import auth_header

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 12, 24, 9, 0, tzinfo=UTC)
BID, CID = "b" * 32, "c" * 32
V1, V2 = "1" * 32, "2" * 32  # verdicts of the first and second answers
ME = CurrentUser(user_id="user_abc")
CHAT = ChatRef(
    chat_id=CID, business_id=BID, user_id="user_abc", messages_db="sessions",
    session=SessionOut(chat_id=CID, business_id=BID, title="Pricing", created_at=NOW,
                       last_active_at=NOW),
)


def _message(seq: int, role: str) -> dict:
    return {"message_id": f"{seq:032d}", "seq": seq, "role": role,
            "content": f"SAMPLE {role} message {seq}", "created_at": NOW + timedelta(minutes=seq)}


def _verdict(verdict_id: str, seq: int, feedback=None) -> dict:
    return {"verdict_id": verdict_id, "message_id": f"{seq:032d}", "kb_chunk_ids": None,
            "feedback": feedback}


def _verdict_body(seq: int) -> dict:
    return {"message_id": f"{seq:032d}", "verdict": "viable", "body_json": "{}",
            "summary": f"SAMPLE summary {seq}", "kb_chunk_ids": "p1,p2",
            "created_at": NOW + timedelta(minutes=seq)}


class World:
    def __init__(self):
        self.alpha, self.sessions_db = FakeDatabase(), FakeDatabase()
        self.databases = Databases({"alpha": self.alpha, "sessions": self.sessions_db})

    def queue_branch_from_first_answer(self):
        """A chat of Q1, A1 (V1), Q2, A2 (V2); the founder branches from A1."""
        self.sessions_db.answers.extend([
            _verdict(V1, 2, feedback="helpful"),  # the answer, in this chat
            _message(2, "board"),  # its message: number 2
            [_message(2, "board"), _message(1, "founder")],  # messages up to 2, newest first
            2,  # copies of the messages
            [_verdict_body(4), _verdict_body(2)],  # verdicts of the chat, newest first
            1,  # copy of the verdict
        ])
        self.alpha.answers.extend([{"n": 3}, 1])  # sessions of the business, the new chat row

    async def branch(self, verdict_id=V1, limit=1000):
        return await service.branch(self.databases, ME, CHAT, verdict_id, limit)

    def writes(self, db: FakeDatabase, start: str) -> list:
        return [c for c in db.calls if c.sql.startswith(start)]


@pytest.fixture
def world() -> World:
    return World()


async def test_a_branch_copies_the_messages_up_to_the_answer(world):
    world.queue_branch_from_first_answer()

    out = await world.branch()

    assert (out.business_id, out.title) == (BID, "Branch of Pricing")
    [page] = [c for c in world.sessions_db.calls if c.sql.startswith("SELECT message_id, seq")
              and "seq < :before_seq" in c.sql]
    assert (page.params["before_seq"], page.params["limit"]) == (3, 100)  # up to and with A1
    [copy] = world.writes(world.sessions_db, "INSERT INTO messages")
    rows = copy.params
    assert [(r["seq"], r["role"], r["content"]) for r in rows] == [
        (1, "founder", "SAMPLE founder message 1"), (2, "board", "SAMPLE board message 2")]
    assert all(r["chat_id"] == out.chat_id and r["business_id"] == BID for r in rows)
    assert [r["created_at"] for r in rows] == [NOW + timedelta(minutes=1),
                                               NOW + timedelta(minutes=2)]  # times kept
    assert {r["message_id"] for r in rows}.isdisjoint({f"{n:032d}" for n in (1, 2)})  # new IDs


async def test_only_the_copied_answers_verdicts_come_along_without_feedback(world):
    world.queue_branch_from_first_answer()
    out = await world.branch()
    [messages] = world.writes(world.sessions_db, "INSERT INTO messages")
    new_answer_id = messages.params[1]["message_id"]
    [copy] = world.writes(world.sessions_db, "INSERT INTO verdicts")
    [row] = copy.params  # A2's verdict was not copied: A2 is after the branch point
    assert (row["chat_id"], row["message_id"], row["business_id"]) == \
        (out.chat_id, new_answer_id, BID)
    assert (row["summary"], row["kb_chunk_ids"]) == ("SAMPLE summary 2", "p1,p2")
    assert row["verdict_id"] not in (V1, V2)
    assert "feedback" not in copy.sql  # the founder chooses Helpful or Wrong again


async def test_the_new_session_row_is_written_last_in_alpha(world):
    world.queue_branch_from_first_answer()
    out = await world.branch()
    [chat] = world.writes(world.alpha, "INSERT INTO chats")
    assert chat.params["chat_id"] == out.chat_id
    assert (chat.params["business_id"], chat.params["user_id"], chat.params["messages_db"]) == \
        (BID, "user_abc", "sessions")
    assert world.alpha.calls[-1] is chat


async def test_a_copy_that_fails_leaves_no_session_to_see(world):
    world.sessions_db.answers.extend([_verdict(V1, 2), _message(2, "board"),
                                      [_message(2, "board")], RuntimeError("db down")])
    world.alpha.answers.append({"n": 0})
    with pytest.raises(RuntimeError):
        await world.branch()
    assert world.writes(world.alpha, "INSERT INTO chats") == []


async def test_an_answer_not_in_this_session_is_404(world):
    world.sessions_db.answers.append(None)
    with pytest.raises(ApiError) as caught:
        await world.branch(verdict_id=V2)
    assert caught.value.status == 404
    [lookup] = world.sessions_db.calls
    assert lookup.params == {"verdict_id": V2, "chat_id": CID, "business_id": BID}
    assert world.alpha.calls == []


async def test_a_full_business_is_409_and_nothing_is_copied(world):
    world.sessions_db.answers.extend([_verdict(V1, 2), _message(2, "board")])
    world.alpha.answers.append({"n": 5})
    with pytest.raises(ApiError) as caught:
        await world.branch(limit=5)
    assert (caught.value.status, caught.value.code) == (409, "session_limit")
    assert world.writes(world.sessions_db, "INSERT") == []
    assert world.writes(world.alpha, "INSERT") == []


async def test_a_long_title_is_cut_to_80_characters(world):
    world.queue_branch_from_first_answer()
    long_chat = CHAT.model_copy(update={"session": CHAT.session.model_copy(
        update={"title": "x" * 80})})
    out = await service.branch(world.databases, ME, long_chat, V1, 1000)
    assert len(out.title) == 80 and out.title.startswith("Branch of x")


async def test_every_statement_is_keyed_by_the_business(world):
    world.queue_branch_from_first_answer()
    await world.branch()
    for call in [*world.sessions_db.calls, *world.alpha.calls]:
        rows = call.params if isinstance(call.params, list) else [call.params]
        for row in rows:
            assert row.get("business_id") == BID


async def test_the_log_holds_counts_only(world, caplog):
    world.queue_branch_from_first_answer()
    with caplog.at_level("INFO"):
        await world.branch()
    [record] = [r for r in caplog.records if r.getMessage() == "session branched"]
    assert (record.messages, record.verdicts) == (2, 1)
    assert "SAMPLE" not in caplog.text and "Pricing" not in caplog.text


# --- the endpoint ------------------------------------------------------------------------------

CONSENTED = {"version": CONSENT_VERSION, "anonymised_use": False, "created_at": NOW,
             "account_deleted_at": None}
CHAT_ROW = {"chat_id": CID, "business_id": BID, "messages_db": "sessions", "title": "Pricing",
            "created_at": NOW, "last_active_at": NOW}
URL = f"/api/sessions/{CID}/verdicts/{V1}/branch"


def _app(world):
    app = create_app(Settings(_env_file=None, app_env="production"))
    app.dependency_overrides[get_databases] = lambda: world.databases
    return app


@pytest.fixture
def client(world) -> TestClient:
    return TestClient(_app(world), headers=auth_header())


def test_post_branch_makes_the_new_session(client, world):
    world.alpha.answers.extend([CONSENTED, CHAT_ROW])
    world.queue_branch_from_first_answer()
    response = client.post(URL)
    assert response.status_code == 201
    body = response.json()
    assert set(body) == {"chat_id", "business_id", "title", "created_at", "last_active_at"}
    assert len(body["chat_id"]) == 32 and body["title"] == "Branch of Pricing"


def test_someone_elses_session_is_404_and_nothing_is_copied(client, world):
    world.alpha.answers.extend([CONSENTED, None])
    assert client.post(URL).status_code == 404
    assert world.sessions_db.calls == []


@pytest.mark.parametrize("url", [
    f"/api/sessions/{CID}/verdicts/not-an-id/branch",
    f"/api/sessions/{CID.upper()}/verdicts/{V1}/branch",
])
def test_bad_ids_are_422(client, world, url):
    world.alpha.answers.append(CONSENTED)
    assert client.post(url).status_code == 422


def test_unknown_fields_in_a_body_change_nothing(client, world):
    # The endpoint takes no body: the browser can't choose the business or the messages.
    world.alpha.answers.extend([CONSENTED, CHAT_ROW])
    world.queue_branch_from_first_answer()
    response = client.post(URL, json={"business_id": "d" * 32, "up_to_seq": 99})
    assert response.status_code == 201 and response.json()["business_id"] == BID


def test_sign_in_is_needed(world):
    assert TestClient(_app(world)).post(URL).status_code == 401


def test_consent_is_needed(client, world):
    world.alpha.answers.append(None)
    assert client.post(URL).status_code == 403
    assert world.sessions_db.calls == []
