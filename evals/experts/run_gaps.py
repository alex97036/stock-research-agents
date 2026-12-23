"""Can the expert say "not stated" when the search hands it passages that only look relevant?

Uses the passages the search kept for these questions, from data/find-wmt_10k_2026.json.
"""

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "rag"))
from run import load

from stock_research.experts import buffett, model
from stock_research.rag.find import candidates, keep

ABSENT = ["w27", "w37", "w39", "w44", "w45"]
PRESENT = ["w10", "w12", "w16", "w33", "w41"]
REPEATS = 3

if __name__ == "__main__":
    spec, index = load("wmt_10k_2026")
    scores = {}
    for name in ("find-wmt_10k_2026", "find-tables"):
        for id, found in json.loads(Path(f"data/{name}.json").read_text()).items():
            if isinstance(found, dict):
                scores.setdefault(id, {}).update(found)
    by_id = {q["id"]: q for q in spec["questions"]}
    questions, passages = [], {}
    for id in sorted(ABSENT + PRESENT):
        questions.append({"id": id, "principle": "", "question": by_id[id]["question"], "why": ""})
        scored = [(scores[id][str(p.id)], p) for p in
                  candidates(index, by_id[id]["question"], [], spec["ticker"], spec["as_of"])]
        passages[id] = [p for _, p in sorted(keep(scored), key=lambda pair: -pair[0])]
    with ThreadPoolExecutor(REPEATS) as pool:
        runs = list(pool.map(lambda _: buffett.EXPERT.answer_questions(model.ask, questions, passages)[0],
                             range(REPEATS)))
    for q in questions:
        kind = "absent" if q["id"] in ABSENT else "present"
        got = [next(a for a in run if a["id"] == q["id"]) for run in runs]
        print(q["id"], kind, len(passages[q["id"]]), "passages",
              [(a["answer"], a["check"]) for a in got], q["question"])
        print("    ", got[0]["finding"], [x["quote"][:150] for x in got[0]["quotes"]])
