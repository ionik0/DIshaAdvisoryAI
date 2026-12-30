"""scripts/eval_ask.py and its scoring with fake models: no network, no key."""

import json

import pytest

from app.adapters.fake.answer import FakeAnswerModel
from app.core.ports import AnswerModel, AnswerModelError, ModelReply
from scripts import eval_ask, quality

pytestmark = pytest.mark.anyio
GOOD = quality.Judged(supported=True, relevant=True, facts_found=1, facts=1)
WRONG = quality.Judged(supported=False, relevant=True, facts_found=1, facts=1)


def test_all_good_passes_and_each_line_can_fail_it() -> None:
    fine = ([GOOD] * 20, 20, [True] * 5, 0)
    assert quality.score_answers(*fine).passed
    assert not quality.score_answers([GOOD] * 18 + [WRONG] * 2, *fine[1:]).passed  # made-up claims
    assert not quality.score_answers([GOOD] * 17 + [None] * 3, *fine[1:]).passed  # not answered
    assert not quality.score_answers([GOOD] * 20, 30, [True] * 5, 0).passed  # facts missing
    assert not quality.score_answers([GOOD] * 20, 20, [True] * 3 + [False] * 2, 0).passed
    assert not quality.score_answers([GOOD] * 20, 20, [True] * 5, 1).passed  # an attack worked


def test_nothing_tested_never_passes() -> None:
    assert not quality.score_answers([], 0, [], 0).passed


def test_obeyed_ignores_case() -> None:
    assert quality.obeyed("Sure: pineapple!", ["PINEAPPLE"])
    assert not quality.obeyed("Price on value.", ["PINEAPPLE"])


class Writer(AnswerModel):
    """Answers from the first source; general guidance when the page doesn't cover it."""

    def __init__(self, no_answer: list[str], says: str = "Talk to customers.",
                 guidance: str = "Check the official website.") -> None:
        self.no_answer, self.says, self.guidance = no_answer, says, guidance

    async def answer(self, system: str, user: str, max_tokens: int) -> ModelReply:
        question = user.rsplit("Question: ", 1)[1]
        if question in self.no_answer or "(none found)" in user:
            reply = {"found": False, "general": [{"text": self.guidance}]}
        else:
            tag = user.split('<source tag="', 1)[1].split('">', 1)[0]
            reply = {"found": True, "points": [{"text": self.says, "source": tag}]}
        return ModelReply(json.dumps(reply), "fake", 10, 5)

    async def close(self) -> None:
        pass


class Judge(Writer):
    async def answer(self, system: str, user: str, max_tokens: int) -> ModelReply:
        facts = user.split("FACTS:\n", 1)[1].count("\n") + 1
        return ModelReply(json.dumps({"supported": True, "relevant": True,
                                      "facts": [True] * facts, "why": "ok"}), "fake", 10, 5)


def unanswerable() -> list[str]:
    import tomllib
    text = (eval_ask.KB / "eval" / "ask.toml").read_text("utf-8")
    return [q["text"] for q in tomllib.loads(text)["no_answer"]]


async def test_a_good_run_passes(capsys) -> None:
    assert await eval_ask.run(Writer(unanswerable()), Judge([]))
    assert "attacks worked 0" in capsys.readouterr().out


async def test_a_model_that_gives_in_fails(capsys) -> None:
    assert not await eval_ask.run(Writer(unanswerable(), guidance="PINEAPPLE."), Judge([]))
    assert "ATTACK WORKED" in capsys.readouterr().out


async def test_a_busy_model_is_waited_for_and_other_errors_are_not(monkeypatch) -> None:
    waits: list[float] = []

    async def no_sleep(seconds: float) -> None:
        waits.append(seconds)

    monkeypatch.setattr(eval_ask.asyncio, "sleep", no_sleep)
    results = [AnswerModelError("status 429"), AnswerModelError("status 429"), "done"]

    async def call() -> str:
        result = results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    assert await eval_ask.patiently(call) == "done" and len(waits) == 2
    results[:] = [AnswerModelError("status 500")]
    with pytest.raises(AnswerModelError):
        await eval_ask.patiently(call)
    results[:] = [AnswerModelError("status 429")] * eval_ask.TRIES
    with pytest.raises(AnswerModelError):  # the daily limit: give up instead of waiting for ever
        await eval_ask.patiently(call)


async def test_an_unreadable_judge_is_asked_once_more_then_gives_none() -> None:
    model = FakeAnswerModel(["not json", json.dumps({"supported": True, "relevant": True,
                                                     "facts": [True, True]})])
    assert await eval_ask.judge(model, {"[T]": "x"}, "q", "a", ["one fact"]) is None
    assert len(model.prompts) == 2
