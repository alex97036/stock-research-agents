"""Check that tables can be found, and that adding them did not hide what was found before.

Scores saved by earlier runs are reused, since a passage's score does not depend on the others.
Run: .venv/bin/python evals/rag/run_tables.py
"""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from functools import partial

from run import ROOT, load, rank_of_first, saved

from stock_research.rag.find import OWN_WORDING, candidates, keep
from stock_research.rag.rerank import score

# The figures missed before tables were read, found by reading the filing.
WALMART_TABLES = {
    "w08": ["Total retail units: Owned 5,678"],
    "w09": ["Description of the Matter: Contingencies"],
    "w15": ["Free cash flow: Fiscal Years Ended January 31, 2026 $14,923"],
    "w19": ["Moody's Investors Service: Commercial paper P-1; Long-term debt Aa2"]}


def main() -> None:
    path = ROOT / "data/find-tables.json"
    scores = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    for name in ("tables", "wmt_10k_2026", "nvda_10k_2026", "tsm_20f_2025"):
        spec, index = load(name)
        if name == "wmt_10k_2026":
            old = json.loads((ROOT / f"data/find-{name}.json").read_text())["results"]
            before = {i: {k: s for k, s in r["ranking"] if k in r["searched"][:OWN_WORDING]}
                      for i, r in old.items()}
        else:
            before = {i: dict(r["ranking"]) for i, r in saved(name).get("semantic", {}).items()}
        outcome: dict[str, list] = {}
        sizes = {"before": 0, "after": 0}
        for q in spec["questions"]:
            known = {str(k): v for k, v in before.get(q["id"], {}).items()}
            known |= scores.get(q["id"], {})
            pool = candidates(index, q["question"], [], q.get("ticker") or spec["ticker"],
                              spec["as_of"])
            if before and not set(before[q["id"]]) <= {p.id for p in pool}:
                raise SystemExit(f"{q['id']}: adding tables changed the text candidates")
            if name in ("nvda_10k_2026", "tsm_20f_2025"):
                continue  # the same text candidates and scores give the same answers
            unseen = [p for p in pool if str(p.id) not in known]
            with ThreadPoolExecutor(4) as workers:
                for p, s in zip(unseen, workers.map(partial(score, q["question"]), unseen),
                                strict=True):
                    known[str(p.id)] = round(s, 3)
            scores[q["id"]] = known
            path.write_text(json.dumps(scores), encoding="utf-8")
            evidence = q["evidence"] or WALMART_TABLES.get(q["id"], [])
            group = q.get("answer_in", "text")
            runs = {"after": pool}
            if before:
                runs["before"] = [index.get(int(i)) for i in before[q["id"]]]
            for label, passages in runs.items():
                kept = keep(sorted(((known[str(p.id)], p) for p in passages), key=lambda x: -x[0]))
                sizes[label] += len(kept)
                good = (bool(rank_of_first([p for _, p in kept], evidence)) if evidence
                        else not kept)
                outcome.setdefault(f"{group} {label}", []).append((q["id"], good))
        if not outcome:
            print(f"\n{name}: text candidates unchanged for all {len(spec['questions'])}")
            continue
        print(f"\n{name}: passages kept per question",
              {k: round(v / len(spec["questions"]), 1) for k, v in sizes.items()})
        for label, rows in sorted(outcome.items()):
            print(f"  {label}: {sum(g for _, g in rows)}/{len(rows)}, "
                  f"failed {[i for i, g in rows if not g]}", flush=True)


if __name__ == "__main__":
    main()
