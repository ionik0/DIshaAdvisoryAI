"""The answer check (code, not a model): tags on every sentence, numbers from cited sources."""

import time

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


@pytest.mark.parametrize(("sentence", "known"), [
    ("Apply at seedfund.startupindia.gov.in [T].", True),
    ("Join https://chat.whatsapp.com/KbD6 [T].", True),
    ("Join chat.whatsapp.com [T].", True),  # the site alone
    ("Join https://chat.whatsapp.com/OTHER [T].", False),
    ("Apply at startupindia-gov.in.net/pay [T].", False),
    ("Apply at whatsapp.com [T].", False),
    ("Talk to ten customers, e.g. in your college [T].", True),  # no address in it
])
def test_an_address_must_be_in_the_cited_source(sentence: str, known: bool) -> None:
    text = "Apply at Seedfund.StartupIndia.gov.in. Join: https://chat.whatsapp.com/KbD6"
    assert (check.failure(sentence, {"[T]": text}) is None) is known


@pytest.mark.parametrize("line", [
    "Pay at evil.com.", "Pay at https://evil.com/x.gov.in now.", "Pay at gov.in.evil.com.",
    "Pay at https://gov.in@evil.com.", "Pay at https://evil.com?x=.gov.in today.",
])
def test_general_guidance_may_only_name_government_sites(line: str) -> None:
    assert check.general_failure([line]) == "link in general guidance"
    assert check.general_failure(["Check www.gst.gov.in or incometax.gov.in/iec."]) is None


def test_a_web_page_may_only_pass_on_government_addresses() -> None:
    text = "Register at startupindia.gov.in and pay at startup-india-pay.com."
    web, own = "[Web: inc42.com, Dec 2026]", "[FAQ: Disha Advisory, Dec 2026]"
    assert check.failure(f"Register at startupindia.gov.in {web}.", {web: text}) is None
    assert check.failure(f"Pay at startup-india-pay.com {web}.", {web: text}) == (
        "link not in its source")
    assert check.failure(f"Pay at startup-india-pay.com {own}.", {own: text}) is None


@pytest.mark.parametrize("address", [
    "evil.ru", "pay.live", "evil.club", "bit.ly/x", "evil\u3002com", "\u0435vil.com", "a@evil.ru",
    "ev\u200bil.dev", "HTTPS://EVIL.STORE/x", "evil.com:port/x", "evil.com..now", "(evil.com),",
])
def test_no_made_up_address_gets_through(address: str) -> None:
    assert check.general_failure([f"Pay at {address} now."]) == "link in general guidance"
    assert check.failure(f"Pay at {address} now [T].", {"[T]": "Pay the fee."}) is not None


@pytest.mark.parametrize("text", [
    "Build it with Node.js, save plan.pdf, e.g. for schools, i.e. small ones.",
    "Prices rose 2.5 percent. Talk to customers...then decide.", "Rs. 500 vs. Rs. 900",
])
def test_ordinary_text_has_no_address(text: str) -> None:
    assert check.links(text) == set()


def test_no_text_can_make_the_address_check_slow() -> None:
    started = time.perf_counter()
    for piece in ("a.", "a-", "a-.", "www.", "://", "a@"):
        check.links(piece * 10_000)
    assert time.perf_counter() - started < 2  # the first version took 6 s on 8,000 letters
