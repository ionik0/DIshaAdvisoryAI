"""Helpful or Wrong under a board answer (feature 3). Fakes only: no real database or KB."""

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from app.adapters.fake.database import FakeDatabase
from app.adapters.fake.knowledge import FakeKnowledgeBase
from app.adapters.fake.redactor import FakeRedactor
from app.core.config import Settings
from app.core.db import Databases, get_databases
from app.core.ports import KnowledgeBaseError
from app.core.security import ApiError
from app.features.agents.service import get_redactor
from app.features.consent.config import CONSENT_VERSION
from app.features.knowledge.service import get_knowledge
from app.features.sessions.service import ChatRef, SessionOut
from app.features.verdicts import service
from app.features.verdicts.models import FeedbackInput
from app.main import create_app
from tests.clerk_test_keys import auth_header

NOW = datetime(2026, 12, 22, 9, 0, tzinfo=UTC)
BID, CID, VID, MID = "b" * 32, "c" * 32, "e" * 32, "f" * 32
P1 = "11111111-1111-4111-8111-111111111111"
P2 = "22222222-2222-4222-9222-222222222222"
CHAT = ChatRef(
    chat_id=CID, business_id=BID, user_id="user_abc", messages_db="sessions",
    session=SessionOut(chat_id=CID, business_id=BID, title="Pricing", created_at=NOW,
                       last_active_at=NOW),
)
CITED = {"verdict_id": VID, "kb_chunk_ids": f"{P1},{P2}", "feedback": None}


class World:
    def __init__(self):
        self.sessions_db = FakeDatabase()
        self.databases = Databases({"sessions": self.sessions_db})
        self.kb = FakeKnowledgeBase()
        self.redactor = FakeRedactor({"Asha Rao": "<PERSON>"})

    async def feedback(self, verdict="helpful", note=None, kb="fake"):
        return await service.give_feedback(
            self.databases, CHAT, VID, FeedbackInput(verdict=verdict, note=note),
            kb=self.kb if kb == "fake" else None, redactor=self.redactor, now=NOW,
        )


@pytest.fixture
def world() -> World:
    return World()


# --- the service ------------------------------------------------------------------------------


@pytest.mark.anyio
async def test_feedback_is_saved_and_sent_to_the_kb_for_the_cited_passages(world):
    world.sessions_db.answers.append(CITED)

    out = await world.feedback("wrong", note="Asha Rao says this GST rate changed")

    assert (out.verdict_id, out.feedback.value) == (VID, "wrong")
    read, update = world.sessions_db.calls
    # Only this answer, in this session, of this business (rule 9).
    assert "verdict_id = :verdict_id AND chat_id = :chat_id AND business_id = :business_id" \
        in read.sql
    assert update.sql.startswith("UPDATE verdicts SET feedback = :feedback, feedback_at = :now")
    assert "WHERE verdict_id = :verdict_id AND business_id = :business_id" in update.sql
    assert update.params == {"verdict_id": VID, "business_id": BID, "feedback": "wrong",
                             "now": NOW}
    [call] = world.kb.feedback_calls
    assert (call.business_id, call.chunk_ids, call.verdict) == (BID, (P1, P2), "wrong")
    assert call.note == "<PERSON> says this GST rate changed"  # personal details removed first


@pytest.mark.anyio
async def test_an_answer_that_cited_no_kb_passage_is_saved_only(world):
    world.sessions_db.answers.append({**CITED, "kb_chunk_ids": None})
    out = await world.feedback("helpful")
    assert out.feedback.value == "helpful"
    assert world.kb.feedback_calls == []


@pytest.mark.anyio
async def test_the_same_click_again_does_not_ask_the_kb_again(world):
    world.sessions_db.answers.append({**CITED, "feedback": "helpful"})
    await world.feedback("helpful")
    assert world.kb.feedback_calls == []


@pytest.mark.anyio
async def test_a_note_on_the_same_choice_is_sent(world):
    world.sessions_db.answers.append({**CITED, "feedback": "wrong"})
    await world.feedback("wrong", note="The rate is 18% now")
    assert world.kb.feedback_calls[0].note == "The rate is 18% now"


@pytest.mark.anyio
async def test_a_note_of_spaces_only_counts_as_no_note(world):
    world.sessions_db.answers.append(CITED)
    await world.feedback("wrong", note="    ")
    assert world.kb.feedback_calls[0].note is None
    assert world.redactor.seen == []


@pytest.mark.anyio
async def test_a_kb_that_does_not_answer_does_not_lose_the_choice(world, caplog):
    world.sessions_db.answers.append(CITED)
    world.kb.feedback_answers.append(KnowledgeBaseError("kb 404"))

    out = await world.feedback("wrong", note="Asha Rao")

    assert out.feedback.value == "wrong"
    assert world.sessions_db.calls[1].sql.startswith("UPDATE verdicts")
    assert "not passed to the kb" in caplog.text
    assert "Asha" not in caplog.text and P1 not in caplog.text  # the log holds no text or IDs


@pytest.mark.anyio
async def test_without_the_kb_the_choice_is_still_saved(world):
    world.sessions_db.answers.append(CITED)
    out = await world.feedback("helpful", kb=None)
    assert out.feedback.value == "helpful"


@pytest.mark.anyio
async def test_an_answer_not_in_this_session_is_404(world):
    world.sessions_db.answers.append(None)
    with pytest.raises(ApiError) as caught:
        await world.feedback("helpful")
    assert caught.value.status == 404
    assert len(world.sessions_db.calls) == 1  # nothing changed
    assert world.kb.feedback_calls == []


@pytest.mark.anyio
async def test_the_list_gives_each_answer_and_its_choice(world):
    world.sessions_db.answers.append([
        {"verdict_id": VID, "message_id": MID, "feedback": "wrong"},
        {"verdict_id": "d" * 32, "message_id": "a" * 32, "feedback": None},
    ])
    out = await service.feedback_of_chat(world.databases, CHAT, limit=50)
    assert [(a.message_id, a.feedback) for a in out] == [(MID, "wrong"), ("a" * 32, None)]
    call = world.sessions_db.calls[0]
    assert "WHERE chat_id = :chat_id AND business_id = :business_id" in call.sql
    assert call.params == {"chat_id": CID, "business_id": BID, "limit": 50}


def test_a_note_longer_than_500_characters_is_refused():
    with pytest.raises(ValueError):
        FeedbackInput(verdict="wrong", note="x" * 501)
    with pytest.raises(ValueError):
        FeedbackInput(verdict="maybe")


# --- the endpoints ----------------------------------------------------------------------------

CONSENTED = {"version": CONSENT_VERSION, "anonymised_use": False, "created_at": NOW,
             "account_deleted_at": None}
CHAT_ROW = {"chat_id": CID, "business_id": BID, "messages_db": "sessions", "title": "Pricing",
            "created_at": NOW, "last_active_at": NOW}
URL = f"/api/sessions/{CID}/verdicts/{VID}/feedback"


@pytest.fixture
def alpha() -> FakeDatabase:
    return FakeDatabase()


@pytest.fixture
def client(alpha, world) -> TestClient:
    app = create_app(Settings(_env_file=None, app_env="production"))
    dbs = Databases({"alpha": alpha, "sessions": world.sessions_db})
    app.dependency_overrides[get_databases] = lambda: dbs
    app.dependency_overrides[get_knowledge] = lambda: world.kb
    app.dependency_overrides[get_redactor] = lambda: world.redactor
    return TestClient(app, headers=auth_header())


def test_post_feedback(client, alpha, world):
    alpha.answers.extend([CONSENTED, CHAT_ROW])
    world.sessions_db.answers.append(CITED)
    response = client.post(URL, json={"verdict": "helpful"})
    assert response.status_code == 200
    assert response.json() == {"verdict_id": VID, "feedback": "helpful"}
    assert len(world.kb.feedback_calls) == 1


def test_list_feedback(client, alpha, world):
    alpha.answers.extend([CONSENTED, CHAT_ROW])
    world.sessions_db.answers.append([{"verdict_id": VID, "message_id": MID, "feedback": None}])
    response = client.get(f"/api/sessions/{CID}/verdicts")
    assert response.status_code == 200
    assert response.json() == [{"verdict_id": VID, "message_id": MID, "feedback": None}]


def test_someone_elses_session_is_404_and_nothing_changes(client, alpha, world):
    alpha.answers.extend([CONSENTED, None])  # the chat isn't this founder's
    response = client.post(URL, json={"verdict": "wrong"})
    assert response.status_code == 404
    assert world.sessions_db.calls == [] and world.kb.feedback_calls == []


@pytest.mark.parametrize("body", [
    {"verdict": "maybe"},
    {"verdict": "wrong", "note": "x" * 501},
    {"verdict": "wrong", "chunk_ids": [P1]},  # the browser can't choose the passages
    {},
])
def test_bad_input_is_422(client, alpha, body):
    alpha.answers.append(CONSENTED)
    response = client.post(URL, json=body)
    assert response.status_code == 422
    assert "x" * 50 not in response.text  # the submitted note is not echoed back


@pytest.mark.parametrize("url", [
    f"/api/sessions/{CID}/verdicts/not-an-id/feedback",
    f"/api/sessions/{CID.upper()}/verdicts/{VID}/feedback",
])
def test_bad_ids_are_422(client, alpha, url):
    alpha.answers.append(CONSENTED)
    assert client.post(url, json={"verdict": "helpful"}).status_code == 422


def test_sign_in_is_needed(alpha, world):
    app = create_app(Settings(_env_file=None, app_env="production"))
    app.dependency_overrides[get_databases] = lambda: Databases({"alpha": alpha})
    response = TestClient(app).post(URL, json={"verdict": "helpful"})
    assert response.status_code == 401


def test_consent_is_needed(client, alpha):
    alpha.answers.append(None)  # no consent record
    response = client.post(URL, json={"verdict": "helpful"})
    assert response.status_code == 403
