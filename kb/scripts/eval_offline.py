"""Offline quality check: the test questions against the real content and the real models,
with no database (run from kb/ after download_models.py; loads about 2 GB of RAM):

    uv run python scripts/eval_offline.py

Only the two searches are stand-ins here: meaning over all passages in memory, keyword as plain
word overlap (Oracle Text on the server). Everything after them (RRF, reranker, gate) is the code
/retrieve runs. An answer is the top 3. Reports hit@3 (a suitable file is in the top 3)
and MRR (1 / rank of the best suitable file, 0 if missing) against the plan's lines: 0.80 and 0.60,
for the English and the Hinglish questions separately (both must pass), and checks that no
off-topic question gets a passage through the gate. Scores are kept, so the
report covers several gate values from one run; misses show what their expected file scored.
`--only TEXT` reruns just the questions whose text contains TEXT (a partial run, not a gate).

This is the quality gate (K14, ANSWERS 112): a full run ends with "GATE: PASS" (exit code 0) or
"GATE: FAIL" (exit code 1) at the current gate value. Run it before merging any change to KB
content or search, and never merge on FAIL. The scoring rule is in scripts/quality.py.
The answers /ask writes are tested by scripts/eval_ask.py. The same questions run against
the live database in Slice 7.
"""

from __future__ import annotations

import asyncio
import sys
import time
import tomllib
from pathlib import Path

import numpy as np

KB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KB))

from app.adapters.onnx.runtime import load_engines  # noqa: E402
from app.core.config import Settings  # noqa: E402
from app.core.engines import GATE  # noqa: E402
from app.core.ports import Row  # noqa: E402
from app.features.ingestion import chunking  # noqa: E402
from app.features.ingestion.files import read_item  # noqa: E402
from app.features.retrieval.repository import CANDIDATES, keyword_terms  # noqa: E402
from app.features.retrieval.service import Profile, score_candidates  # noqa: E402
from scripts import quality  # noqa: E402

GATES = sorted({0.05, 0.1, 0.15, GATE})  # scores are kept, so every gate is checked in one run


async def main(only: str | None) -> bool:
    """Prints the report; True when the run passes at the current gate."""
    files: list[str] = []  # each passage's file id, like "faq/how-to-price-product"
    rows: list[Row] = []  # the passages as the database returns them, untagged
    for path in sorted((KB / "content").rglob("*.md")):
        item = read_item(path)
        file_id = f"{path.parent.name}/{path.stem}"
        for text in chunking.passages(item.title, item.text):
            rows.append({"chunk_id": str(len(rows)), "text": text,
                         "industries": None, "plans": None, "agent_roles": None,
                         "country": None, "city": None, "business_id": None})
            files.append(file_id)
    sets = tomllib.loads((KB / "eval" / "questions.toml").read_text("utf-8"))
    off_topic = sets["off_topic"]
    groups = {"English": sets["question"], "Hinglish": sets["hinglish"]}  # each must pass
    if only:  # a quick rerun of a few questions: --only "runway" matches question text
        groups = {name: [q for q in group if only.lower() in q["text"].lower()]
                  for name, group in groups.items()}
        groups = {name: group for name, group in groups.items() if group}
    questions = [q for group in groups.values() for q in group]

    engines = load_engines(Settings(_env_file=None, app_env="development"))
    texts = [row["text"] for row in rows]
    vectors = np.array([v for i in range(0, len(texts), 16)
                        for v in await engines.embedder.embed(texts[i:i + 16])])
    words = [set(text.lower().split()) for text in texts]

    async def scored(query: str) -> list[tuple[float, str]]:
        """Every reranked candidate as (score, file id), best first, before the gate."""
        qv = np.array((await engines.embedder.embed([query]))[0])
        by_meaning = [rows[i] for i in np.argsort(-(vectors @ qv))[:CANDIDATES]]
        terms = [t.strip("{}") for t in keyword_terms(query).split(" ACCUM ") if t]
        overlap = [(sum(t in words[i] for t in terms), i) for i in range(len(rows))]
        by_keyword = [rows[i] for n, i in sorted(overlap, reverse=True)[:CANDIDATES] if n]
        found = await score_candidates(engines.reranker, query, Profile(), by_meaning, by_keyword)
        return sorted(((score, files[int(row["chunk_id"])]) for score, row in found), reverse=True)

    started, results = time.perf_counter(), []
    for number, q in enumerate(questions + off_topic, start=1):
        if number % 10 == 0:
            print(f"... {number}/{len(questions) + len(off_topic)} questions", flush=True)
        results.append(await scored(q["text"]))
    on, off = results[:len(questions)], results[len(questions):]
    print(f"{len(questions)} questions, {len(off_topic)} off-topic, {len(rows)} passages, "
          f"{time.perf_counter() - started:.0f}s")

    passed, start = bool(groups), 0
    for name, group in groups.items():
        ranked, start = on[start:start + len(group)], start + len(group)
        passed &= _report(name, [quality.suitable(q) for q in group], ranked, off)

    print(f"misses at the current gate {GATE}:")
    for q, ranked in zip(questions, on, strict=True):
        wanted = quality.suitable(q)
        if not set(wanted) & set(quality.top_files(ranked, GATE)):
            found = max((s for s, f in ranked if f in wanted), default=None)
            score = "not in the 20 candidates" if found is None else f"{found:.3f}"
            print(f"  {q['text']!r}: expected {' or '.join(wanted)} scored {score}; "
                  f"best was {ranked[0][1]} {ranked[0][0]:.3f}")
    print("off-topic best scores:")
    for q, ranked in zip(off_topic, off, strict=True):
        print(f"  {q['text']!r}: {ranked[0][0]:.3f} {ranked[0][1]}" if ranked else "  none")
    return passed


def _report(name: str, expected: list[list[str]], on: list[quality.Ranked],
            off: list[quality.Ranked]) -> bool:
    """One line per gate value for one group of questions; True when it passes at GATE."""
    print(f"{name}, {len(expected)} questions:")
    for gate in GATES:
        result = quality.score(expected, on, off, gate)
        print(f"gate {gate:.2f}: hit@3 {result.hit_at_3:.2f} (line {quality.HIT_LINE})  "
              f"MRR {result.mrr:.2f} (line {quality.MRR_LINE})  "
              f"off-topic passed {result.off_topic_passed}/{result.off_topic} (line 0)  "
              f"{'PASS' if result.passed else 'FAIL'}")
    return quality.score(expected, on, off, GATE).passed


if __name__ == "__main__":
    only = sys.argv[sys.argv.index("--only") + 1] if "--only" in sys.argv else None
    passed = asyncio.run(main(only))
    if only:
        print("partial run (--only): not a gate")
    else:
        print(f"GATE: {'PASS' if passed else 'FAIL'} at gate {GATE}")
        sys.exit(0 if passed else 1)
