"""The answer check (code, not a model): tags on every sentence, numbers from cited sources."""

import pytest

from app.features.ask import check

A = "[Disha Method: Disha Advisory, Dec 2026]"
B = "[Benchmark figures: Damodaran, Dec 2026]"
SOURCES = {A: "Price on value. Most founders charge Rs 1,00,000 a year.",
           B: "gross-margin: 71.50 percent (2026)"}


@pytest.mark.parametrize("answer", [
    f"Price on value {A}.",
    f"Price on value {A}. Margins are about 71.5 percent {B}.",
    f"Charge about Rs. 1,00,000 a year {A}.",  # "Rs." does not end the sentence
    f"Charge 100000 a year {A}.",  # same number, written without commas
    f"Price on value. {A}",  # tag just after the full stop
    f"Margins are 71.5% and you should price on value {A} {B}.",
])
def test_good_answers_pass(answer: str) -> None:
    assert check.failure(answer, SOURCES) is None


@pytest.mark.parametrize(("answer", "reason"), [
    ("", "empty"),
    (f"Price on value {A}. Raise prices every month.", "sentence without a tag"),
    (f"Price on value {A}\nAlso hire fast.", "sentence without a tag"),
    ("Price on value [Disha Method: Made Up, Jan 2026].", "unknown tag"),
    (f"Margins are about 80 percent {B}.", "number not in its source"),
    (f"Margins are about 71.5 percent {A}.", "number not in its source"),  # wrong source cited
    (f"Charge Rs 2,00,000 a year {A}.", "number not in its source"),
])
def test_bad_answers_fail_with_a_reason(answer: str, reason: str) -> None:
    assert check.failure(answer, SOURCES) == reason


def test_numbers_are_compared_as_digits() -> None:
    assert check.numbers("Rs 1,00,000 and 12.50% in 2026") == {"100000", "12.5", "2026"}


def test_cited_lists_each_used_source_once_in_order() -> None:
    answer = f"One {B}. Two {A}. Three {B}."
    assert check.cited(answer, SOURCES) == [B, A]


def test_tagged_puts_the_tag_on_each_sentence_and_drops_written_tags() -> None:
    shown = check.tagged("Price on value. Keep it simple!", A)
    assert shown == f"Price on value {A}. Keep it simple {A}."
    assert check.tagged(f"Charge Rs. 99 {B}.", A) == f"Charge Rs. 99 {A}."
    assert check.tagged("  ", A) == ""
