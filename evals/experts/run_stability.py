"""How often does the expert reach another verdict from exactly the same evidence?

Run: .venv/bin/python evals/experts/run_stability.py RUN_FOLDER:CIK ...
"""

import json
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from stock_research.experts import buffett, model
from stock_research.experts.facts import build

REPEATS = 5


def load(folder, cik):
    run = json.loads(Path(folder, "buffett.json").read_text())
    facts = json.loads(Path(f"data/facts/CIK{int(cik):010d}.json").read_text())
    close = model.price(run["ticker"], run["analysis_date"])["price"]
    return build(facts, run["ticker"], run["analysis_date"], close), run["answers"]


if __name__ == "__main__":
    cases = [load(*arg.split(":")) for arg in sys.argv[1:]]
    with ThreadPoolExecutor(8) as pool:
        jobs = [[pool.submit(buffett.EXPERT.judge, model.ask, *case) for _ in range(REPEATS)]
                for case in cases]
        results = [[job.result() for job in group] for group in jobs]
    for (sheet, _), group in zip(cases, results, strict=True):
        print(sheet.ticker, "stance", dict(Counter(o["stance"] for o, _, _ in group)),
              "problems left", sum(len(p) for _, p, _ in group))
        for p in buffett.PRINCIPLES:
            seen = Counter(v["verdict"] for o, _, _ in group for v in o["principles"]
                           if v["principle"] == p.id)
            print(f"  {p.name}: {dict(seen)}")
