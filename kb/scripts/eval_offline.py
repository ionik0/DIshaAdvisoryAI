"""Offline quality check: the test questions against the real content and the real models,
with no database (run from kb/ after download_models.py; loads about 2 GB of RAM):

    uv run python scripts/eval_offline.py

Mirrors /retrieve: meaning search + keyword search (plain word overlap here, Oracle Text on the
server) -> RRF -> reranker -> gate -> top 3. Reports hit@3 (the expected file is in the top 3)
and MRR (1 / rank of the expected file, 0 if missing) against the plan's lines: 0.80 and 0.60,
and checks that no off-topic question gets a passage through the gate. Scores are kept, so the
report covers several gate values from one run; misses show what their expected file scored.
`--only TEXT` reruns just the questions whose text contains TEXT.
The full gate, with citation accuracy, runs on the live database in Slice 6.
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
from app.features.ingestion import chunking  # noqa: E402
from app.features.ingestion.files import read_item  # noqa: E402
from app.features.retrieval import ranking  # noqa: E402
from app.features.retrieval.repository import keyword_terms  # noqa: E402

HIT_LINE, MRR_LINE, TOP = 0.80, 0.60, 3
GATES = (0.05, 0.1, 0.15, GATE)  # scores are kept, so every gate is checked in one run


async def main(only: str | None) -> None:
    passages: list[tuple[str, str]] = []  # (file id like "faq/how-to-price-product", text)
    for path in sorted((KB / "content").rglob("*.md")):
        item = read_item(path)
        file_id = f"{path.parent.name}/{path.stem}"
        passages += [(file_id, f"{item.title}\n\n{text}") for text in chunking.split(item.text)]
    sets = tomllib.loads((KB / "eval" / "questions.toml").read_text("utf-8"))
    questions, off_topic = sets["question"], sets["off_topic"]
    if only:  # a quick rerun of a few questions: --only "runway" matches question text
        questions = [q for q in questions if only.lower() in q["text"].lower()]

    engines = load_engines(Settings(_env_file=None, app_env="development"))
    texts = [text for _, text in passages]
    vectors = np.array([v for i in range(0, len(texts), 16)
                        for v in await engines.embedder.embed(texts[i:i + 16])])
    words = [set(text.lower().split()) for text in texts]

    async def scored(query: str) -> list[tuple[float, str]]:
        """Every reranked candidate as (score, file id), best first, before the gate."""
        qv = np.array((await engines.embedder.embed([query]))[0])
        by_meaning = [str(i) for i in np.argsort(-(vectors @ qv))[:20]]
        terms = [t.strip("{}") for t in keyword_terms(query).split(" ACCUM ") if t]
        overlap = [(sum(t in words[i] for t in terms), i) for i in range(len(texts))]
        by_keyword = [str(i) for n, i in sorted(overlap, reverse=True)[:20] if n]
        fused = ranking.rrf([by_meaning, by_keyword])
        best = sorted(fused, key=fused.__getitem__, reverse=True)[:20]
        scores = await engines.reranker.score(query, [texts[int(i)] for i in best])
        return sorted(((s, passages[int(i)][0]) for s, i in zip(scores, best, strict=True)),
                      reverse=True)

    started, results = time.perf_counter(), []
    for number, q in enumerate(questions + off_topic, start=1):
        if number % 10 == 0:
            print(f"... {number}/{len(questions) + len(off_topic)} questions", flush=True)
        results.append(await scored(q["text"]))
    on, off = results[:len(questions)], results[len(questions):]
    print(f"{len(questions)} questions, {len(off_topic)} off-topic, {len(passages)} passages, "
          f"{time.perf_counter() - started:.0f}s")

    for gate in GATES:
        hits, reciprocal = 0, 0.0
        for q, ranked in zip(questions, on, strict=True):
            top = [file_id for s, file_id in ranked if s >= gate][:TOP]
            if q["expected"] in top:
                hits += 1
                reciprocal += 1 / (top.index(q["expected"]) + 1)
        leaks = sum(1 for ranked in off if ranked and ranked[0][0] >= gate)
        n = max(len(questions), 1)
        ok = hits / n >= HIT_LINE and reciprocal / n >= MRR_LINE and leaks == 0
        print(f"gate {gate:.2f}: hit@3 {hits / n:.2f} (line {HIT_LINE})  "
              f"MRR {reciprocal / n:.2f} (line {MRR_LINE})  "
              f"off-topic passed {leaks}/{len(off)} (line 0)  {'PASS' if ok else 'FAIL'}")

    print(f"misses at the current gate {GATE}:")
    for q, ranked in zip(questions, on, strict=True):
        top = [file_id for s, file_id in ranked if s >= GATE][:TOP]
        if q["expected"] not in top:
            expected = max((s for s, f in ranked if f == q["expected"]), default=None)
            score = "not in the 20 candidates" if expected is None else f"{expected:.3f}"
            print(f"  {q['text']!r}: expected {q['expected']} scored {score}; "
                  f"best was {ranked[0][1]} {ranked[0][0]:.3f}")
    print("off-topic best scores:")
    for q, ranked in zip(off_topic, off, strict=True):
        print(f"  {q['text']!r}: {ranked[0][0]:.3f} {ranked[0][1]}" if ranked else "  none")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[sys.argv.index("--only") + 1] if "--only" in sys.argv else None))
