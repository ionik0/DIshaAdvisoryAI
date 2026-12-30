"""The quality gate's PASS/FAIL rule (K14) on made-up results: no models needed."""

import pytest

from scripts import quality

A, B, C, D = "faq/a", "faq/b", "faq/c", "faq/d"


def test_rank_one_everywhere_passes() -> None:
    result = quality.score([[A], [B]], [[(0.9, A)], [(0.8, B), (0.2, A)]], [[(0.01, C)]], gate=0.1)
    assert (result.hit_at_3, result.mrr, result.off_topic_passed) == (1.0, 1.0, 0)
    assert result.passed


def test_mrr_counts_the_rank_and_only_the_top_three() -> None:
    second = [(0.9, C), (0.8, A)]
    fourth = [(0.9, C), (0.8, D), (0.7, B), (0.6, A)]  # rank 4 is outside the top 3
    result = quality.score([[A], [A]], [second, fourth], [], gate=0.1)
    assert result.hit_at_3 == 0.5 and result.mrr == 0.25


def test_passages_under_the_gate_do_not_count() -> None:
    result = quality.score([[A]], [[(0.05, A)]], [], gate=0.1)
    assert result.hit_at_3 == 0.0 and not result.passed


def test_a_drop_below_either_line_fails() -> None:
    good, miss = [(0.9, A)], [(0.9, C)]
    # 4 of 5 found = hit@3 0.80 (on the line) passes; 3 of 5 fails.
    assert quality.score([[A]] * 5, [good] * 4 + [miss], [], gate=0.1).passed
    assert not quality.score([[A]] * 5, [good] * 3 + [miss] * 2, [], gate=0.1).passed
    # hit@3 is fine but every hit is at rank 3: MRR 0.33 is under 0.60.
    third = [(0.9, C), (0.8, D), (0.7, A)]
    assert not quality.score([[A]] * 5, [third] * 5, [], gate=0.1).passed


def test_one_off_topic_answer_fails_the_gate() -> None:
    result = quality.score([[A]], [[(0.9, A)]], [[(0.0, B)], [(0.3, C)]], gate=0.1)
    assert result.off_topic_passed == 1 and not result.passed


def test_any_suitable_file_counts_and_the_best_rank_is_used() -> None:
    """A question answered from the FAQ instead of the playbook is answered well (ANSWERS 113)."""
    ranked = [(0.9, C), (0.8, B), (0.7, A)]
    result = quality.score([[A, B]], [ranked], [], gate=0.1)
    assert result.hit_at_3 == 1.0 and result.mrr == 0.5  # B at rank 2 beats A at rank 3
    assert quality.suitable({"text": "q", "expected": A, "also": [B]}) == [A, B]
    assert quality.suitable({"text": "q", "expected": A}) == [A]


def test_no_questions_never_passes() -> None:
    assert not quality.score([], [], [], gate=0.1).passed


def test_expected_and_results_must_match_in_number() -> None:
    with pytest.raises(ValueError):
        quality.score([[A], [B]], [[(0.9, A)]], [], gate=0.1)


@pytest.mark.anyio
async def test_the_eval_script_runs_end_to_end_with_fake_models(monkeypatch, capsys) -> None:
    """The real content and questions, fake models: the report and the gate line agree."""
    from app.adapters.fake.embedder import FakeEmbedder
    from app.adapters.fake.reranker import FakeReranker
    from app.core.engines import Engines
    from scripts import eval_offline

    monkeypatch.setattr(eval_offline, "load_engines",
                        lambda settings: Engines(FakeEmbedder(), FakeReranker()))
    passed = await eval_offline.main(None)
    report = capsys.readouterr().out
    assert isinstance(passed, bool)
    groups = [line for line in report.splitlines()
              if line.startswith(f"gate {eval_offline.GATE:.2f}:")]
    assert len(groups) == 2  # English and Hinglish, each on its own
    assert passed == all(line.endswith("PASS") for line in groups)
    assert "misses at the current gate" in report and "off-topic best scores:" in report
