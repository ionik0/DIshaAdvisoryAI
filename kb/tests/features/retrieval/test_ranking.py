"""Pure ranking steps."""

import datetime as dt

import pytest

from app.features.retrieval import ranking
from app.features.retrieval.models import Profile
from tests.features.retrieval.rows import benchmark, chunk


def test_rrf_puts_rows_both_searches_found_on_top() -> None:
    scores = ranking.rrf([["a", "b", "c"], ["c", "d"]])
    assert max(scores, key=scores.__getitem__) == "c"
    assert scores["a"] == 1 / 61


def test_boost_is_neutral_for_untagged_rows_and_unknown_profiles() -> None:
    assert ranking.boost(chunk("a", "x", country=None), Profile(), "cmo") == 1.0


def test_boost_rewards_matches_and_cuts_mismatches() -> None:
    profile = Profile(industry="fintech", plan="starter")
    match = chunk("a", "x", industries=",fintech,", plans=",starter,", agent_roles=",cfo,")
    other = chunk("b", "x", industries=",edtech,")
    assert ranking.boost(match, profile, "cfo") > 1.0
    assert ranking.boost(other, profile, "cfo") < 1.0


def test_boost_prefers_the_founders_country_and_own_documents() -> None:
    india = Profile(country="IN")
    assert ranking.boost(chunk("a", "x", country="IN"), india, "cmo") == ranking.MATCH
    assert ranking.boost(chunk("b", "x", country="US"), india, "cmo") == ranking.FOREIGN
    assert ranking.boost(chunk("c", "x", country="GLOBAL"), india, "cmo") == 1.0
    own = chunk("d", "x", country=None, business_id="biz1")
    assert ranking.boost(own, Profile(), "cmo") == ranking.OWN_DOCUMENT


def test_tag_types_cannot_be_mixed_up() -> None:
    assert ranking.tag_type(chunk("a", "x", collection="scenarios")) == "Illustrative Scenario"
    assert ranking.tag_type(chunk("b", "x", collection="about")) == "About Disha"
    assert ranking.tag_type(chunk("c", "x", business_id="biz1")) == "Your Documents"
    dataset = chunk("d", "x", collection="datasets", tag_type="Market Data")
    assert ranking.tag_type(dataset) == "Market Data"


def test_source_tags_are_numbered_when_they_repeat() -> None:
    tag = ranking.source_tag("Disha Method", "Disha Advisory", dt.date(2026, 12, 9))
    assert tag == "[Disha Method: Disha Advisory, Dec 2026]"
    assert ranking.number_repeats([tag, tag, "[FAQ: X, Jan 2026]"]) == [
        tag, "[Disha Method: Disha Advisory, Dec 2026 (2)]", "[FAQ: X, Jan 2026]"]


def test_token_estimate() -> None:
    assert ranking.estimate_tokens("one two three") == 4
    assert ranking.estimate_tokens(" ".join(["w"] * 250)) == 334


def test_benchmarks_need_a_metric_word_in_the_question_and_prefer_own_country() -> None:
    rows = [benchmark("gross-margin", "GLOBAL", 2026), benchmark("gross-margin", "IN", 2025),
            benchmark("churn-rate")]
    words = ranking.query_words("What gross margin should a SaaS have?")
    picked = ranking.pick_benchmarks(rows, words, "IN", 3)
    assert [(r["metric"], r["geography"]) for r in picked] == [("gross-margin", "IN")]


def test_the_plan_ids_are_dev01s_current_plans() -> None:
    """dev01 changed the plans on 2026-12-18 (Growth replaced Pro pack). Update both together."""
    import pytest
    from pydantic import ValidationError

    from app.core.vocab import Plan

    assert {plan.value for plan in Plan} == {"free", "starter", "growth", "pro_monthly",
                                             "pro_yearly"}
    assert Profile(plan="growth").plan == "growth"
    with pytest.raises(ValidationError):
        Profile(plan="pro_pack")


@pytest.mark.parametrize(("value", "unit", "sent"), [
    ("2.3988", "percent", ("2.4", "percent")),
    ("71.5", "percent", ("71.5", "percent")),
    ("5.0000", "percent", ("5", "percent")),
    ("0.0345", "percent", ("0.03", "percent")),
    ("-3.25", "percent", ("-3.3", "percent")),
    ("2.35", "multiple", ("2.35", "multiple")),
    ("1463865525.0000", "count", ("146.4", "crore")),
    ("197692", "count", ("197692", "count")),
    ("100", "count", ("100", "count")),
    ("2694.7", "USD", ("2695", "USD")),
    ("1250000", "USD", ("1.3", "million USD")),
    ("25000000", "INR", ("2.5", "crore INR")),
])
def test_figures_are_rounded_as_people_write_them(value, unit, sent) -> None:
    assert ranking.readable(value, unit) == sent
