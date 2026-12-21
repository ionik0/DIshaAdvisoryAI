from pathlib import Path

import pytest

from app.features.ingestion.chunking import split
from app.features.ingestion.files import read_item, read_register


def test_short_text_is_one_passage() -> None:
    assert split("One.\n\nTwo.") == ["One.\n\nTwo."]


def test_no_passage_is_longer_than_the_limit() -> None:
    text = ("Sentence " + "word " * 30 + ". ") * 50
    assert all(len(p.split()) <= 250 for p in split(text))


def test_no_words_are_lost() -> None:
    text = "\n\n".join("alpha beta gamma " * 40 for _ in range(10))
    assert sum(len(p.split()) for p in split(text)) == len(text.split())


HEADER = ('+++\nsource = "disha-website"\ncollection = "faq"\ntitle = "Q"\n'
          'published_on = 2026-12-09\ncountry = "IN"\n+++\n')


def test_item_file_is_read(tmp_path: Path) -> None:
    path = tmp_path / "a.md"
    path.write_text(
        '+++\nsource = "disha-website"\ncollection = "faq"\ntitle = "Q"\n'
        'published_on = 2026-12-09\ncountry = "IN"\n+++\nAnswer text.\n', encoding="utf-8"
    )
    item = read_item(path)
    assert (item.title, item.text.strip()) == ("Q", "Answer text.")


def test_file_without_header_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "a.md"
    path.write_text("No header", encoding="utf-8")
    with pytest.raises(ValueError, match="header"):
        read_item(path)


def test_duplicate_register_entries_are_refused(tmp_path: Path) -> None:
    entry = (
        '[[source]]\nid = "x-src"\nname = "X"\nurl = "https://x.org"\nlicence = "CC BY 4.0"\n'
        'terms_checked_on = 2026-12-09\nreviewer = "lead"\ntag_type = "Market Data"\n'
        'refresh = "monthly"\n'
    )
    path = tmp_path / "sources.toml"
    path.write_text(entry * 2, encoding="utf-8")
    with pytest.raises(ValueError, match="twice"):
        read_register(path)


def test_register_refuses_plain_http(tmp_path: Path) -> None:
    path = tmp_path / "sources.toml"
    path.write_text(
        '[[source]]\nid = "x-src"\nname = "X"\nurl = "http://x.org"\nlicence = "CC BY 4.0"\n'
        'terms_checked_on = 2026-12-09\nreviewer = "lead"\ntag_type = "Market Data"\n'
        'refresh = "monthly"\n', encoding="utf-8"
    )
    with pytest.raises(ValueError):
        read_register(path)


def test_the_file_key_comes_from_the_files_place(tmp_path: Path) -> None:
    folder = tmp_path / "about"
    folder.mkdir()
    path = folder / "02-consulting-model.md"
    path.write_text(HEADER + "Text.\n", encoding="utf-8")
    assert read_item(path).key == "about/02-consulting-model"


def test_a_key_in_the_header_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "a.md"
    path.write_text(HEADER.replace("+++\n", '+++\nkey = "faq/other"\n', 1) + "Text.\n",
                    encoding="utf-8")
    with pytest.raises(ValueError, match="key comes from the file"):
        read_item(path)
