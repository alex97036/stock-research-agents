"""Compare searches of the text (not tables) on labelled questions, with Qwen3 8B's reordering when it has been run.

A passage counts as relevant when it contains any of a question's evidence strings.
Run: .venv/bin/python evals/rag/run.py [nvda_10k_2026|tsm_20f_2025]
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from stock_research.rag.chunking import normalize
from stock_research.rag.embedding import embed_documents, embed_query
from stock_research.rag.index import FilingIndex

ROOT = Path(__file__).resolve().parents[2]
MODES = ("keyword", "semantic", "hybrid")
DEPTH = 20


def load(name: str) -> tuple[dict, FilingIndex]:
    spec = json.loads((ROOT / f"evals/rag/{name}.json").read_text(encoding="utf-8"))
    return spec, FilingIndex(ROOT / "data/filings.sqlite", embed_documents, embed_query)


def reranked_path(name: str, mode: str) -> Path:
    return ROOT / f"data/reranked-{name}-{mode}.json"


def saved(name: str) -> dict[str, dict]:
    """Reorderings made by run_rerank.py, by the search they started from."""
    paths = {m: reranked_path(name, m) for m in ("hybrid", "semantic")}
    return {m: json.loads(p.read_text())["results"] for m, p in paths.items() if p.exists()}


def rank_of_first(passages, evidence: list[str]) -> int | None:
    wanted = [normalize(e) for e in evidence]
    for rank, passage in enumerate(passages, start=1):
        text = normalize(passage.text)
        if any(e in text for e in wanted):
            return rank
    return None


def main() -> None:
    questions = sys.argv[1] if len(sys.argv) > 1 else "nvda_10k_2026"
    spec, index = load(questions)
    reranked = saved(questions)
    names = MODES + tuple(f"{m}+qwen" for m in reranked)
    rows = []
    for q in spec["questions"]:
        row = {"id": q["id"], "set": q["set"]}
        for mode in MODES:
            found = index.search(q["question"], spec["ticker"], spec["as_of"], mode, DEPTH,
                                 kind="text")
            row[mode] = rank_of_first(found, q["evidence"])
        for mode, results in reranked.items():
            order = [index.get(i) for i, _ in results[q["id"]]["ranking"]]
            row[f"{mode}+qwen"] = rank_of_first(order, q["evidence"])
        rows.append(row)
        print(row["id"], *(f"{n}={row[n] or '-'}" for n in names))

    print(f"\n{'set':<10}{'n':<4}{'search':<15}{'hit@1':>7}{'hit@5':>7}{'hit@20':>8}{'MRR':>7}")
    for group in dict.fromkeys(["all", *(r["set"] for r in rows)]):
        chosen = [r for r in rows if group in ("all", r["set"])]
        for name in names:
            ranks = [r[name] for r in chosen]
            hits = [sum(1 for r in ranks if r and r <= k) for k in (1, 5, 20)]
            mrr = sum(1 / r for r in ranks if r) / len(ranks)
            print(f"{group:<10}{len(chosen):<4}{name:<15}{hits[0]:>7}{hits[1]:>7}{hits[2]:>8}"
                  f"{mrr:>7.2f}")
    for name in names[len(MODES):]:
        for base in ("hybrid", "semantic"):
            gained = [r["id"] for r in rows if (r[name] or 99) <= 5 < (r[base] or 99)]
            lost = [r["id"] for r in rows if (r[base] or 99) <= 5 < (r[name] or 99)]
            print(f"{name} vs {base} in the top 5: gained {gained}, lost {lost}")


if __name__ == "__main__":
    main()
