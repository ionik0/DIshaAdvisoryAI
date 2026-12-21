"""The quality gate's scoring (K14): plain functions with no models, so the PASS/FAIL rule is
tested on its own (tests/test_quality.py). scripts/eval_offline.py feeds it real results.

A question is answered well when one of its suitable files (eval/questions.toml: "expected"
plus any "also") is in the top 3 passages that pass the gate. hit@3 is the share of such
questions; MRR averages 1 / rank of the best-placed suitable file (0 when none is there). An
off-topic question must get nothing through the gate.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

HIT_LINE, MRR_LINE, TOP = 0.80, 0.60, 3

Ranked = list[tuple[float, str]]  # (reranker score, file id), best first


@dataclass(frozen=True)
class Scores:
    questions: int
    hit_at_3: float
    mrr: float
    off_topic: int
    off_topic_passed: int  # off-topic questions that got a passage through the gate

    @property
    def passed(self) -> bool:
        return (self.questions > 0 and self.hit_at_3 >= HIT_LINE and self.mrr >= MRR_LINE
                and self.off_topic_passed == 0)


def top_files(ranked: Ranked, gate: float) -> list[str]:
    """The files of the first three passages that pass the gate."""
    return [file_id for score, file_id in ranked if score >= gate][:TOP]


def suitable(question: dict) -> list[str]:
    """The files that answer a question from eval/questions.toml."""
    return [question["expected"], *question.get("also", [])]


def score(expected: list[Sequence[str]], on_topic: list[Ranked], off_topic: list[Ranked],
          gate: float) -> Scores:
    """Scores one run at one gate value. `expected[i]` (the suitable files) belongs to
    `on_topic[i]`."""
    if len(expected) != len(on_topic):
        raise ValueError("one list of suitable files per on-topic question")
    hits, reciprocal = 0, 0.0
    for files, ranked in zip(expected, on_topic, strict=True):
        ranks = [rank for rank, file_id in enumerate(top_files(ranked, gate), 1)
                 if file_id in files]
        if ranks:
            hits += 1
            reciprocal += 1 / min(ranks)
    leaks = sum(1 for ranked in off_topic if ranked and ranked[0][0] >= gate)
    n = len(expected)
    return Scores(questions=n, hit_at_3=hits / n if n else 0.0, mrr=reciprocal / n if n else 0.0,
                  off_topic=len(off_topic), off_topic_passed=leaks)
