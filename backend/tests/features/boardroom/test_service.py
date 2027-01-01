"""The boardroom session, end to end with fakes: model, redactor, databases, counters."""

import asyncio
import json
from collections.abc import AsyncGenerator
from datetime import UTC, date, datetime
from decimal import Decimal

import anyio
import pytest

from app.adapters.fake.counters import FakeCounters
from app.adapters.fake.database import FakeDatabase
from app.adapters.fake.llm import FakeLLM, LLMCall
from app.adapters.fake.redactor import FakeRedactor
from app.core.db import Databases, DatabaseUnavailableError
from app.core.ports import LLMBusyError, LLMOutputError
from app.features.boardroom import service
from app.features.plans import service as plans
from app.features.plans.service import ModelTier
from app.features.quotas.service import Kind, Reservation
from app.features.sessions.service import ChatRef, SessionOut
from app.features.users.service import CurrentUser

pytestmark = pytest.mark.anyio

ME = CurrentUser(user_id="user_abc")
WHEN = datetime(2026, 12, 3, 9, 0, tzinfo=UTC)
BID, CID = "b" * 32, "c" * 32
QUESTION = "I am Asha. Should I sell kulhad chai at ₹40 a cup? I have ₹3,00,000."
BUSINESS_ROW = {
    "business_id": BID, "name": "Kulhad Co.", "industry": "food-beverage",
    "business_size": "micro", "team_size": Decimal(2), "capital_inr": Decimal(300000),
    "users_count": None, "paying_users": None, "created_at": WHEN,
}
RESERVATION = Reservation(user_id="user_abc", kind=Kind.BOARD_SESSION,
                          period_start=date(2026, 11, 30), fair_use_key="fair:k")


def _chat() -> ChatRef:
    session = SessionOut(chat_id=CID, business_id=BID, title="Pricing", created_at=WHEN,
                         last_active_at=WHEN)
    return ChatRef(chat_id=CID, business_id=BID, user_id="user_abc", messages_db="sessions",
                   session=session)


def _message_row(seq: int, role: str, content: str) -> dict:
    return {"message_id": f"{seq:032d}", "seq": Decimal(seq), "role": role, "content": content,
            "created_at": WHEN}


def _plan(executives, clarify=None) -> str:
    return json.dumps({"executives": executives, "clarifying_question": clarify})


def _finding(**changes) -> str:
    body = {"summary": "Price per cup.", "points": [], "risks": [], "calculations": [],
            "questions_for_founder": [], "confidence": "medium", **changes}
    return json.dumps(body)


def _verdict(answer="It can work at ₹40 a cup with your ₹3,00,000.", **changes) -> str:
    body = {"verdict": "viable", "answer": answer, "conditions": [], "next_steps": ["Test it"],
            "risks": [], "assumptions": [], "pivots": [], "follow_up": None,
            "confidence": "medium", **changes}
    return json.dumps(body)


class World:
    """Fake databases, counters, model and redactor for one session."""

    def __init__(self):
        self.alpha = FakeDatabase()
        self.sessions_db = FakeDatabase()
        self.counters = FakeCounters()
        self.llm = FakeLLM()
        self.redactor = FakeRedactor({"Asha": "<PERSON>"})
        self.alpha.answers.append(BUSINESS_ROW)  # then confirmed facts: none (empty queue)
        self.sessions_db.answers.extend([[], []])  # no earlier messages, no verdict summaries

    def saves_two_messages(self):
        self.sessions_db.answers.extend(
            [1, _message_row(1, "founder", QUESTION), 1, _message_row(2, "board", "answer")]
        )

    def session(self, question=QUESTION, plan=None) -> AsyncGenerator[str, None]:
        """The session's event stream, not started yet."""
        board = service.Board(
            databases=Databases({"alpha": self.alpha, "sessions": self.sessions_db}),
            counters=self.counters, llm=self.llm, redactor=self.redactor,
        )
        return service.run(board, ME, _chat(), question, RESERVATION,
                           plan or plans.get_plan("free"))

    async def run(self, question=QUESTION, plan=None) -> list[tuple[str, dict]]:
        return [_event(text) async for text in self.session(question, plan)]

    def refunded(self) -> bool:
        return any(c.sql.startswith("UPDATE allowance_usage") for c in self.alpha.calls)

    def usage_saved(self) -> bool:
        return any(c.sql.startswith("INSERT INTO model_usage") for c in self.alpha.calls)


def _event(text: str) -> tuple[str, dict]:
    name = text.split("\n")[0].removeprefix("event: ")
    return name, json.loads(text.split("\n")[1].removeprefix("data: "))


class SlowLLM(FakeLLM):
    """Like FakeLLM, but call number `stuck_at` (from 0) never returns: a model still working."""

    def __init__(self, stuck_at: int) -> None:
        super().__init__()
        self.stuck_at = stuck_at
        self.stuck = asyncio.Event()  # set once that call has started

    async def complete(self, model, system, user, max_tokens, json_mode, reasoning=None):
        if len(self.calls) == self.stuck_at:
            self.calls.append(LLMCall(model, system, user, max_tokens, json_mode, reasoning))
            self.stuck.set()
            await asyncio.Event().wait()  # until cancelled
        return await super().complete(model, system, user, max_tokens, json_mode, reasoning)


class WaitingDatabase(FakeDatabase):
    """Like FakeDatabase, but each write waits for the event loop once, as a real database call
    does. A cancelled task stops at such a wait, which is what the session's bookkeeping must
    survive."""

    async def execute(self, sql, params):
        await asyncio.sleep(0)
        return await super().execute(sql, params)

    async def execute_many(self, sql, rows):
        await asyncio.sleep(0)
        return await super().execute_many(sql, rows)


def _leaving_world(stuck_at: int) -> World:
    world = World()
    world.llm = SlowLLM(stuck_at)
    waiting = WaitingDatabase()
    waiting.answers.extend(world.alpha.answers)
    world.alpha = waiting
    return world


async def _leave_while_the_model_works(world: World) -> None:
    """The founder closes the tab while the model is working. Starlette (ASGI 2.3, which uvicorn
    reports) then cancels the task that streams the answer, exactly like this."""

    async def stream() -> None:
        async for _ in world.session():
            pass

    async with anyio.create_task_group() as group:
        group.start_soon(stream)
        await world.llm.stuck.wait()
        group.cancel_scope.cancel()
    await asyncio.gather(*service._SETTLING)  # the bookkeeping finishes in its own task


@pytest.fixture
def world() -> World:
    return World()


# --- the happy path ---------------------------------------------------------------------------


async def test_a_question_gets_a_checked_verdict(world):
    world.llm.answers.extend([_plan(["cmo"]), _finding(), _verdict()])
    world.saves_two_messages()

    events = await world.run()

    names = [name for name, _ in events]
    assert names == ["status", "status", "agent_started", "agent_done", "status", "verdict"]
    verdict = events[-1][1]
    assert verdict["verdict"]["verdict"] == "viable"
    assert verdict["agents"] == ["cmo"]
    # Models: the Strategist on 120b, the CMO on 20b. Personal details never reach a model.
    assert [c.model for c in world.llm.calls] == [
        "openai/gpt-oss-120b", "openai/gpt-oss-20b", "openai/gpt-oss-120b"
    ]
    assert all("Asha" not in c.user for c in world.llm.calls)
    # Saved: both messages (the founder's original text), the verdict and the CMO's output.
    inserts = [c for c in world.sessions_db.calls if c.method in ("execute", "execute_many")]
    assert [c.sql.split()[2] for c in inserts] == ["messages", "messages", "verdicts",
                                                    "agent_outputs"]
    assert inserts[0].params["content"] == QUESTION
    assert all(c.params["business_id"] == BID for c in inserts[:3])
    assert not world.refunded()


async def test_numbers_from_calculations_are_allowed(world):
    runway = {"calculator": "runway",
              "inputs": {"cash_inr": 300000, "monthly_expenses_inr": 60000,
                         "monthly_revenue_inr": 0}}
    world.llm.answers.extend([
        _plan(["funding_finder"]),
        _finding(calculations=[runway]),
        _verdict(answer="Your ₹3,00,000 lasts 5 months at ₹60,000 a month."),
    ])
    world.saves_two_messages()
    events = await world.run()
    assert events[-1][0] == "verdict"
    assert events[-1][1]["calculations"][0]["name"] == "runway"
    assert "Runway is 5 months" in world.llm.calls[2].user  # the Strategist saw the result


async def test_context_has_the_business_history_and_calculation_notes(world):
    world.alpha.answers[0] = {**BUSINESS_ROW, "users_count": Decimal(900),
                              "paying_users": Decimal(120)}
    world.sessions_db.answers[0] = [
        _message_row(1, "founder", "Earlier: what price?"),
        _message_row(2, "board", "Earlier answer: ₹35 a cup."),
    ]
    bad_calc = {"calculator": "valuation", "inputs": {}}
    world.llm.answers.extend([
        _plan(["cmo"]),
        _finding(calculations=[bad_calc]),
        _verdict(answer="With 900 users and 120 paying, and ₹35 tried before, test ₹40."),
    ])
    world.saves_two_messages()

    events = await world.run()

    assert events[-1][0] == "verdict"  # 900, 120 and ₹35 are known numbers, so they pass
    agent_message = world.llm.calls[1].user
    assert "Users: 900" in agent_message and "Paying users: 120" in agent_message
    assert "Founder: Earlier: what price?" in agent_message
    assert "Board: Earlier answer" in agent_message
    assert "Calculation valuation: not run (unknown calculator)" in world.llm.calls[2].user


async def test_spotted_facts_are_sent_for_confirmation(world):
    facts = [{"kind": "price_per_unit_inr", "value": "₹40"},
             {"kind": "monthly_revenue_inr", "value": "₹9,99,999"}]  # second one is made up
    world.llm.answers.extend([_plan([]), _verdict(new_facts=facts, summary="Test ₹40 first.")])
    world.saves_two_messages()
    events = await world.run()
    name, data = events[-1]
    assert name == "facts"
    assert [(f["kind"], f["value"]) for f in data["pending"]] == [("price_per_unit_inr", "40")]
    verdict_row = next(c for c in world.sessions_db.calls if "INTO verdicts" in c.sql)
    assert verdict_row.params["summary"] == "Test ₹40 first."


async def test_confirmed_facts_and_summaries_are_in_the_context(world):
    world.alpha.answers.append([{"fact_id": "f" * 32, "kind": "city", "value": "Pune",
                                 "status": "confirmed", "created_at": WHEN}])
    world.sessions_db.answers[0] = [_message_row(1, "founder", "Old question"),
                                    _message_row(2, "board", "A very long old answer")]
    world.sessions_db.answers[1] = [{"message_id": "0" * 31 + "2", "summary": "Short summary"}]
    world.llm.answers.extend([_plan([]), _verdict()])
    world.saves_two_messages()
    await world.run()
    plan_message = world.llm.calls[0].user
    assert "City: Pune" in plan_message
    assert "Board: Short summary" in plan_message and "very long" not in plan_message


async def test_the_strategist_can_only_pick_from_the_plan(world):
    # Free has CMO and Funding Finder; the CFO, a repeat and a made-up name are dropped.
    world.llm.answers.extend([_plan(["cfo", "cmo", "cmo", "hacker"]), _finding(), _verdict()])
    world.saves_two_messages()
    events = await world.run()
    assert events[-1][1]["agents"] == ["cmo"]
    assert len(world.llm.calls) == 3


async def test_no_executives_means_the_strategist_answers_alone(world):
    world.llm.answers.extend([_plan([]), _verdict()])
    world.saves_two_messages()
    events = await world.run()
    assert events[-1][1]["agents"] == []
    assert "Executives' findings: none" in world.llm.calls[1].user


# --- clarifying questions and failures --------------------------------------------------------


async def test_a_clarifying_question_gives_the_session_back_but_counts_for_fair_use(world):
    world.llm.answers.append(_plan([], clarify="What do you sell, and to whom?"))
    world.saves_two_messages()
    events = await world.run("Help?")
    assert events[-1] == ("clarify", {"question": "What do you sell, and to whom?",
                                      "message_id": "0" * 31 + "2"})
    assert world.refunded()
    assert "fair:k" not in world.counters.values  # today's fair-use count was not taken back


async def test_busy_model_fails_fast_and_gives_the_quota_back(world):
    world.llm.answers.append(LLMBusyError("groq 429"))
    events = await world.run()
    assert events[-1] == ("error", {"code": "board_busy",
                                    "detail": "The board is busy. Please try again in a minute."})
    assert world.refunded()
    assert world.counters.values.get("fair:k") == 0
    await asyncio.sleep(0)
    metrics = {k.split(":")[-1]: v for k, v in world.counters.values.items()
               if k.startswith("eval:v1:")}
    assert metrics["busy"] == metrics["failed"] == 1
    assert metrics["tokens"] == 0


@pytest.mark.parametrize(
    ("retry_after_s", "detail"),
    [
        (None, "The board is busy. Please try again in a minute."),
        (45.0, "The board is busy. Please try again in a minute."),
        (60.0, "The board is busy. Please try again in a minute."),
        (61.0, "The board has reached its limit for now. Please try again in about 2 minutes."),
        (600.0, "The board has reached its limit for now. Please try again in about 10 minutes."),
        (3600.0, "The board has reached its limit for now. Please try again in about 1 hour."),
        (7300.0, "The board has reached its limit for now. Please try again in about 3 hours."),
    ],
)
async def test_busy_message_says_how_long_after_a_daily_limit(world, retry_after_s, detail):
    world.llm.answers.append(LLMBusyError("groq 429", retry_after_s=retry_after_s))
    events = await world.run()
    assert events[-1] == ("error", {"code": "board_busy", "detail": detail})
    assert world.refunded()


async def test_plan_in_the_wrong_shape_fails(world):
    world.llm.answers.append("not json")
    events = await world.run()
    assert events[-1][1]["code"] == "board_failed"
    assert world.refunded()


async def test_an_agent_with_a_bad_answer_is_left_out(world):
    world.llm.answers.extend([_plan(["cmo", "funding_finder"]), "bad", _finding(), _verdict()])
    world.saves_two_messages()
    events = await world.run()
    done = [data for name, data in events if name == "agent_done"]
    assert sorted(d["ok"] for d in done) == [False, True]
    assert len(events[-1][1]["agents"]) == 1


async def test_no_agent_answering_fails_the_session(world):
    world.llm.answers.extend([_plan(["cmo"]), "bad", "still bad"])
    events = await world.run()
    assert events[-1][1]["code"] == "board_failed"
    assert world.refunded()


async def test_the_only_specialist_gets_one_format_retry(world):
    world.llm.answers.extend([_plan(["cmo"]), "bad", _finding(), _verdict()])
    world.saves_two_messages()
    events = await world.run()
    assert [data for name, data in events if name == "agent_done"] == [{"agent": "cmo", "ok": True}]
    assert events[-1][0] == "verdict"
    assert "fresh, short JSON object" in world.llm.calls[2].system


async def test_made_up_numbers_get_one_fix_up_retry(world):
    world.llm.answers.extend([
        _plan(["cmo"]), _finding(),
        _verdict(answer="Expect ₹9,00,000 a year."),  # not from the founder or a calculator
        _verdict(),
    ])
    world.saves_two_messages()
    events = await world.run()
    assert events[-1][0] == "verdict"
    assert "numbers that are not in the founder's message" in world.llm.calls[3].user
    assert "900000" in world.llm.calls[3].user


async def test_a_verdict_failing_twice_fails_the_session(world):
    world.llm.answers.extend([_plan(["cmo"]), _finding(), "not json", "still not json"])
    events = await world.run()
    assert events[-1][1]["code"] == "board_failed"
    assert "not the required JSON" in world.llm.calls[3].user
    assert world.refunded()
    assert not any(c.sql.startswith("INSERT INTO messages") for c in world.sessions_db.calls)


async def test_database_down_is_reported_and_quota_given_back(world):
    world.alpha.answers.clear()
    world.alpha.answers.append(DatabaseUnavailableError("alpha", "DPY-6005"))
    events = await world.run()
    assert events[-1][1]["code"] == "unavailable"
    assert world.refunded()


async def test_a_bug_on_our_side_gives_the_session_back(world):
    world.llm.answers.append(RuntimeError("a bug"))
    with pytest.raises(RuntimeError):
        await world.run()
    assert world.refunded()
    assert world.counters.values.get("fair:k") == 0


async def test_a_failed_give_back_is_logged_and_the_cost_still_saved(world):
    world.alpha.answers.extend([[], DatabaseUnavailableError("alpha", "DPY-6005")])
    world.llm.answers.extend([_plan(["cmo"]), "bad"])  # no agent answers: the session fails
    events = await world.run()  # does not raise
    assert events[-1][1]["code"] == "board_failed"
    assert world.usage_saved()


# --- the founder leaving (closing the tab) ------------------------------------------------------


async def test_leaving_while_the_board_works_keeps_the_session_and_saves_the_cost():
    world = _leaving_world(stuck_at=1)  # the Strategist answers, the CMO is still working
    world.llm.answers.append(_plan(["cmo"]))
    await _leave_while_the_model_works(world)
    assert not world.refunded()
    assert "fair:k" not in world.counters.values  # not taken back either
    assert world.usage_saved()  # the Strategist's call is counted toward the spend limit


async def test_leaving_during_the_first_model_call_keeps_the_session():
    world = _leaving_world(stuck_at=0)  # the request reached the model, so it costs us
    await _leave_while_the_model_works(world)
    assert not world.refunded()
    assert "fair:k" not in world.counters.values


async def test_leaving_before_any_model_call_gives_the_session_back(world):
    stream = world.session()
    assert _event(await anext(stream))[1]["step"] == "reading"
    await stream.aclose()  # the stream is closed at an event (how ASGI 2.4 servers stop it)
    assert world.refunded()
    assert world.counters.values.get("fair:k") == 0


async def test_leaving_at_an_event_after_model_calls_keeps_the_session(world):
    world.llm.answers.append(_plan(["cmo"]))
    stream = world.session()
    async for text in stream:
        if _event(text)[0] == "agent_started":
            break
    await stream.aclose()
    assert not world.refunded()
    assert world.usage_saved()


async def test_an_answer_saved_before_a_database_error_keeps_the_session(world):
    world.llm.answers.extend([_plan(["cmo"]), _finding(), _verdict()])
    world.saves_two_messages()
    world.sessions_db.answers.append(DatabaseUnavailableError("sessions", "DPY-6005"))
    events = await world.run()
    assert events[-1][1]["code"] == "unavailable"
    assert not world.refunded()  # the answer is in the session: the founder sees it on reload


# --- round 2 (paid plans) ---------------------------------------------------------------------


async def test_round_two_on_plans_that_have_it(world):
    # Growth (has the CFO), pointed at the free models only for this test (paid models aren't
    # approved).
    growth = plans.get_plan("growth").model_copy(update={"models": ModelTier.FREE})
    world.llm.answers.extend([
        _plan(["cmo", "cfo"]),
        _finding(summary="CMO round one"), _finding(summary="CFO round one"),
        _finding(summary="CMO round two"), _finding(summary="CFO round two"),
        _verdict(),
    ])
    world.saves_two_messages()

    events = await world.run(plan=growth)

    assert ("status", {"step": "discussing"}) in events
    round_two = world.llm.calls[3:5]
    assert all("round one" in call.user for call in round_two)  # each saw the other's findings
    assert "round two" in world.llm.calls[5].user  # the verdict used the round-2 findings


async def test_paid_plan_without_an_approved_model_fails_cleanly(world):
    events = await world.run(plan=plans.get_plan("starter"))
    assert events[-1][1]["code"] == "board_failed"
    assert world.refunded()


# --- usage (tokens and cost, rule 20) ---------------------------------------------------------


def _usage_rows(world) -> list[dict]:
    calls = [c for c in world.alpha.calls if c.sql.startswith("INSERT INTO model_usage")]
    assert len(calls) == 1
    return calls[0].params


async def test_every_model_call_of_a_session_is_saved_per_model(world):
    world.llm.answers.extend([_plan(["cmo", "funding_finder"]), "bad", _finding(), _verdict()])
    world.saves_two_messages()

    await world.run()

    rows = {row["model"]: row for row in _usage_rows(world)}
    # The Strategist planned and wrote the verdict; both agents ran, even the refused one.
    assert rows["openai/gpt-oss-120b"]["calls"] == 2
    assert rows["openai/gpt-oss-20b"]["calls"] == 2
    expected_in = sum(len(c.user) // 4 for c in world.llm.calls)  # FakeLLM's token counts
    assert sum(row["input_tokens"] for row in rows.values()) == expected_in
    assert all(row["business_id"] == BID and row["chat_id"] == CID for row in rows.values())
    assert all(row["kind"] == "board_session" for row in rows.values())


async def test_a_failed_session_still_saves_its_usage(world):
    world.llm.answers.extend([_plan(["cmo"]), _finding(), "not json", "still not json"])
    events = await world.run()
    assert events[-1][1]["code"] == "board_failed"
    rows = {row["model"]: row for row in _usage_rows(world)}
    assert rows["openai/gpt-oss-120b"]["calls"] == 3  # plan and two verdict tries
    assert world.refunded()


async def test_a_session_with_no_model_call_saves_no_usage(world):
    world.alpha.answers.clear()
    world.alpha.answers.append(DatabaseUnavailableError("alpha", "DPY-6005"))
    await world.run()
    assert not any(c.sql.startswith("INSERT INTO model_usage") for c in world.alpha.calls)


def test_models_for_lists_the_strategist_and_specialist_models():
    assert service.models_for(plans.get_plan("free")) == [
        "openai/gpt-oss-120b", "openai/gpt-oss-20b"
    ]


def test_models_for_paid_plans_are_bedrock_india_profiles():
    assert service.models_for(plans.get_plan("starter")) == [
        "in.anthropic.claude-sonnet-5", "in.anthropic.claude-sonnet-5"
    ]
    assert service.models_for(plans.get_plan("pro_yearly")) == [
        "in.anthropic.claude-opus-5", "in.anthropic.claude-sonnet-5"
    ]


def test_models_for_a_plan_without_approved_models_fails(monkeypatch):
    monkeypatch.delitem(service.STRATEGIST_MODELS, plans.get_plan("pro_yearly").models)
    with pytest.raises(service.BoardFailedError):
        service.models_for(plans.get_plan("pro_yearly"))


def test_every_approved_model_has_a_price():
    # A model with no price would be refused by usage.check_budget (fail closed).
    from app.features.usage import service as usage

    for plan in plans.catalogue().plans:
        try:
            models = service.models_for(plan)
        except service.BoardFailedError:
            continue  # paid models not approved yet
        assert all(usage.price_known(model) for model in models)


# --- JSON refused by the provider (Groq json_validate_failed) ---------------------------------


def _refused() -> LLMOutputError:
    return LLMOutputError("the model did not write valid JSON")


async def test_every_call_thinks_little_so_the_json_fits(world):
    world.llm.answers.extend([_plan(["cmo"]), _finding(), _verdict()])
    world.saves_two_messages()
    await world.run()
    assert [c.reasoning for c in world.llm.calls] == ["low", "low", "low"]


async def test_a_refused_agent_answer_leaves_only_that_agent_out(world):
    world.llm.answers.extend([_plan(["cmo", "funding_finder"]), _refused(), _finding(), _verdict()])
    world.saves_two_messages()
    events = await world.run()
    done = [data for name, data in events if name == "agent_done"]
    assert sorted(d["ok"] for d in done) == [False, True]
    assert events[-1][0] == "verdict"


async def test_a_refused_plan_fails_the_session_and_gives_the_quota_back(world):
    world.llm.answers.append(_refused())
    events = await world.run()
    assert events[-1][1]["code"] == "board_failed"
    assert world.refunded()


async def test_a_refused_verdict_gets_the_one_retry(world):
    world.llm.answers.extend([_plan(["cmo"]), _finding(), _refused(), _verdict()])
    world.saves_two_messages()
    events = await world.run()
    assert events[-1][0] == "verdict"
    assert "not the required JSON" in world.llm.calls[3].user
