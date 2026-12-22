"""The KB benchmark rule (docs/BOARD.md, "Quality rules"): a figure the KB returned in this
session passes the number check only with its source tag next to it; an indicative one also
needs "about" or "indicative". Every other number is checked as before."""

import json

import pytest

from app.core.ports import KbFigure
from app.features.verdicts import service

MARGIN = KbFigure(label="[Benchmark figures: Sample Source, Jan 2026]", metric="Gross margin",
                  value="38.5", unit="%", year=2026, indicative=False)
ROUGH = KbFigure(label="[Benchmark figures: Other Source, Feb 2026]", metric="CAC",
                 value="1200", unit="INR", year=2025, indicative=True)


def _verdict(answer: str, **changes) -> service.Verdict:
    body = {"verdict": "viable", "answer": answer, "conditions": [], "next_steps": [],
            "risks": [], "assumptions": [], "pivots": [], "follow_up": None,
            "confidence": "medium", **changes}
    return service.parse(json.dumps(body))


def _bad(answer: str, figures=(MARGIN, ROUGH), **changes) -> list[str]:
    return service.unverified_numbers(_verdict(answer, **changes), [], figures)


@pytest.mark.parametrize(
    "answer",
    [
        "Tea stalls make 38.5% gross margin [Benchmark figures: Sample Source, Jan 2026].",
        "Tea stalls make 38.5% gross margin [Benchmark figures: Sample Source 2026].",  # BOARD.md
        "[benchmark figures: sample source, jan 2026] says 38.5% is typical.",  # tag before
    ],
)
def test_a_figure_with_its_tag_next_to_it_passes(answer):
    assert _bad(answer) == []


def test_a_figure_without_its_tag_fails():
    assert _bad("Tea stalls make 38.5% gross margin.") == ["38.5"]


def test_a_figure_with_another_figures_tag_fails():
    assert _bad("Margin is 38.5% [Benchmark figures: Other Source, Feb 2026].") == ["38.5"]


def test_the_tag_must_be_on_the_same_line():
    # Each part of the verdict is its own line: a tag in the answer doesn't cover a condition.
    verdict_bad = _bad("See [Benchmark figures: Sample Source, Jan 2026].",
                       conditions=["Reach 38.5% gross margin"])
    assert verdict_bad == ["38.5"]


def test_the_tag_must_be_close_to_the_number():
    far = "Margin is 38.5%. " + "Other words here. " * 10 + "[Benchmark figures: Sample Source"
    assert _bad(far) == ["38.5"]


def test_every_use_needs_its_own_tag():
    answer = ("Margin is 38.5% [Benchmark figures: Sample Source, Jan 2026]. "
              + "More text. " * 15 + "Aim for 38.5% too.")
    assert _bad(answer) == ["38.5"]


def test_an_indicative_figure_needs_about():
    tag = "[Benchmark figures: Other Source, Feb 2026]"
    assert _bad(f"CAC is ₹1,200 {tag}.") == ["1200"]
    assert _bad(f"CAC is about ₹1,200 {tag}.") == []
    assert _bad(f"CAC is ₹1,200 (indicative) {tag}.") == []


def test_a_figure_from_no_kb_call_in_this_session_fails():
    # No figures passed in: the same text fails, as before this rule. A tag the KB did not
    # return in this session is not skipped either, so its year is flagged too.
    answer = "Margin is 38.5% [Benchmark figures: Sample Source, Jan 2026]."
    assert _bad(answer, figures=()) == ["2026", "38.5"]


def test_dates_in_this_sessions_passage_tags_are_not_flagged():
    tags = ["[Case Studies: Sample Brand, Mar 2026]"]
    verdict = _verdict("Start small, like one brand [Case Studies: Sample Brand, Mar 2026 (2)].")
    assert service.unverified_numbers(verdict, [], [], tags) == []


def test_no_other_number_can_hide_inside_a_known_tag():
    verdict = _verdict("Fine [Case Studies: Sample Brand, 45% margin].")
    bad = service.unverified_numbers(verdict, [], [], ["[Case Studies: Sample Brand, Mar 2026]"])
    assert bad == ["45"]


def test_a_tag_does_not_cover_a_different_number():
    assert _bad("Margin is 41.2% [Benchmark figures: Sample Source, Jan 2026].") == ["41.2"]


@pytest.mark.parametrize("value", ["about 40", "NaN", "Infinity", "1E999999999", ""])
def test_a_figure_value_that_is_not_a_plain_number_never_passes(value):
    odd = KbFigure(label="[Benchmark figures: Odd, Jan 2026]", metric="m", value=value,
                   unit="%", year=2026, indicative=False)
    assert _bad("Margin is 40.5% [Benchmark figures: Odd, Jan 2026].", figures=(odd,)) == ["40.5"]


def test_founder_numbers_still_pass_without_a_tag():
    verdict = _verdict("With your ₹3,00,000 it can work.")
    assert service.unverified_numbers(verdict, ["I have ₹3,00,000."], [MARGIN]) == []
