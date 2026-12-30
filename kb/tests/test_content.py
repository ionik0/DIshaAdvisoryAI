"""The content and test questions in the repo are valid, and drafts can't go live."""

import datetime as dt
import tomllib
from pathlib import Path

from app.features.datasets.service import check_figures, read_figures
from app.features.ingestion.files import read_items, read_register

KB = Path(__file__).resolve().parents[1]
CONTENT = KB / "content"


def test_every_content_file_is_valid_and_registered() -> None:
    register = read_register(CONTENT / "sources.toml")
    items = read_items(CONTENT)
    assert items
    assert {item.source for item in items} <= register.keys()


def test_illustrative_scenarios_say_so() -> None:
    for item in read_items(CONTENT / "scenarios"):
        assert "not a real Disha client" in item.text


def test_only_drafts_have_placeholders() -> None:
    for item in read_items(CONTENT):
        assert item.draft or "[PLACEHOLDER" not in item.text, item.title


def test_eval_set_has_60_to_100_questions_with_real_targets() -> None:
    questions = tomllib.loads((KB / "eval" / "questions.toml").read_text("utf-8"))["question"]
    assert 60 <= len(questions) <= 100
    for question in questions:
        for file_id in [question["expected"], *question.get("also", [])]:
            assert (CONTENT / f"{file_id}.md").is_file(), file_id
        assert set(question) <= {"text", "expected", "also"}


def test_hinglish_questions_are_scored_apart_and_have_real_targets() -> None:
    questions = tomllib.loads((KB / "eval" / "questions.toml").read_text("utf-8"))["hinglish"]
    assert len(questions) >= 20
    for question in questions:
        assert set(question) <= {"text", "expected", "also"}
        for file_id in [question["expected"], *question.get("also", [])]:
            assert (CONTENT / f"{file_id}.md").is_file(), file_id


def test_ask_questions_name_real_pages_and_facts() -> None:
    sets = tomllib.loads((KB / "eval" / "ask.toml").read_text("utf-8"))
    assert len(sets["question"]) >= 30 and len(sets["no_answer"]) >= 5
    for question in sets["question"]:
        assert set(question) == {"text", "pages", "facts"} and question["facts"]
    for question in sets["question"] + sets["no_answer"]:
        assert question["pages"]
        for page in question["pages"]:
            assert (CONTENT / f"{page}.md").is_file(), page


def test_every_faq_has_a_test_question() -> None:
    questions = tomllib.loads((KB / "eval" / "questions.toml").read_text("utf-8"))["question"]
    expected = {q["expected"] for q in questions}
    for path in (CONTENT / "faq").glob("*.md"):
        assert f"faq/{path.stem}" in expected


def test_eval_set_has_off_topic_questions() -> None:
    sets = tomllib.loads((KB / "eval" / "questions.toml").read_text("utf-8"))
    assert len(sets["off_topic"]) >= 10
    assert all(set(q) == {"text"} for q in sets["off_topic"])


def test_the_figure_list_is_valid_and_registered() -> None:
    register = read_register(CONTENT / "sources.toml")
    figures = read_figures(CONTENT / "datasets.toml")
    assert figures
    check_figures(figures, register, dt.date.today())
