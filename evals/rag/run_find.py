"""Check whether precise questions are found, and unanswerable ones reported as not found.

The first run calls the local model and saves its wordings and scores; later runs only read them.
Run: .venv/bin/python evals/rag/run_find.py wmt_10k_2026
"""

from __future__ import annotations

import json
import sys
import time

from run import ROOT, load, rank_of_first

from stock_research.rag.find import OWN_WORDING, candidates, keep, reword
from stock_research.rag.rerank import MODEL, rerank


def collect(spec: dict, index) -> dict:
    results = {}
    for q in spec["questions"]:
        start = time.perf_counter()
        wordings = reword(q["question"])
        passages = candidates(index, q["question"], wordings, spec["ticker"], spec["as_of"])
        scored = rerank(q["question"], passages)
        results[q["id"]] = {"seconds": round(time.perf_counter() - start, 2),
                            "rewordings": wordings, "searched": [p.id for p in passages],
                            "ranking": [(p.id, round(s, 3)) for s, p in scored]}
        print(q["id"], results[q["id"]]["seconds"], flush=True)
    return results


def main() -> None:
    name = sys.argv[1]
    spec, index = load(name)
    path = ROOT / f"data/find-{name}.json"
    if not path.exists():
        path.write_text(json.dumps({"model": MODEL, "results": collect(spec, index)}, indent=1),
                        encoding="utf-8")
    results = json.loads(path.read_text(encoding="utf-8"))["results"]

    names = ("one wording, best 5", "one wording, score > 0", "three wordings, score > 0")
    kept: dict[str, dict[str, list]] = {n: {} for n in names}
    for q in spec["questions"]:
        r = results[q["id"]]
        own = set(r["searched"][:OWN_WORDING])
        ranking = [(s, index.get(i)) for i, s in r["ranking"]]
        asked = [pair for pair in ranking if pair[1].id in own]
        for n, chosen in zip(names, (asked[:5], keep(asked), keep(ranking)), strict=True):
            kept[n][q["id"]] = [p for _, p in chosen]

    groups: dict[str, list[dict]] = {}
    for q in spec["questions"]:
        groups.setdefault(q["answer_in"], []).append(q)
    for n in names:
        lost = [q["id"] for q in groups["text"]
                if not rank_of_first(kept[n][q["id"]], q["evidence"])]
        total = len(groups["text"])
        print(f"\n{n}\n  answer in the text: found {total - len(lost)}/{total}, missed {lost}")
        for group in ("nowhere", "table", "borderline"):
            empty = [q["id"] for q in groups[group] if not kept[n][q["id"]]]
            print(f"  answer {group}: not found {len(empty)}/{len(groups[group])} {empty}")
        sizes = [len(p) for p in kept[n].values()]
        print(f"  passages kept on average {sum(sizes) / len(sizes):.1f}")
    seconds = [r["seconds"] for r in results.values()]
    print(f"\nseconds per question: {sum(seconds) / len(seconds):.1f}, longest {max(seconds)}")


if __name__ == "__main__":
    main()
