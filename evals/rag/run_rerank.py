"""Save Qwen3 8B's reordering of a search's top 20 for every labelled question.

Slow (one model call per passage), so it is kept apart from run.py, which reads the result.
A passage's score does not depend on the others, so scores saved for one search serve the next.
Run: .venv/bin/python evals/rag/run_rerank.py nvda_10k_2026|tsm_20f_2025 hybrid|semantic
"""

from __future__ import annotations

import json
import sys
import time

from run import DEPTH, load, reranked_path, saved

from stock_research.rag.rerank import MODEL, score


def main() -> None:
    questions, source = sys.argv[1:]
    spec, index = load(questions)
    earlier = saved(questions)
    results = {}
    for q in spec["questions"]:
        known = {i: s for run in earlier.values() for i, s in run[q["id"]]["ranking"]}
        passages = index.search(q["question"], spec["ticker"], spec["as_of"], source, DEPTH,
                                kind="text")
        scores, calls, start = {}, 0, time.perf_counter()
        for passage in passages:
            if passage.id not in known:
                calls += 1
                known[passage.id] = round(score(q["question"], passage), 3)
            scores[passage.id] = known[passage.id]
        ranking = sorted(scores.items(), key=lambda pair: -pair[1])
        results[q["id"]] = {"seconds": round(time.perf_counter() - start, 2), "calls": calls,
                            "ranking": ranking}
        print(q["id"], calls, results[q["id"]]["seconds"], flush=True)
    path = reranked_path(questions, source)
    path.write_text(json.dumps({"model": MODEL, "depth": DEPTH, "results": results}, indent=1),
                    encoding="utf-8")


if __name__ == "__main__":
    main()
