"""Full reading on two more filings, and how far repeating or rewording a question changes it.

Run: .venv/bin/python evals/rag/run_full_read_more.py tsm|wmt
"""

import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import run_full_read as full
from run import ROOT, load
from run_tables import WALMART_TABLES

from stock_research.experts import model

REWORD = """Rewrite each question in a clearly different way that asks for exactly the same fact. \
Do not answer it or add facts. Keep its id.

"""
REWORDED = {"title": "Reworded", "type": "object", "additionalProperties": False,
            "required": ["questions"], "properties": {"questions": {"type": "array", "items": {
                "type": "object", "additionalProperties": False, "required": ["id", "question"],
                "properties": {"id": {"type": "string"}, "question": {"type": "string"}}}}}}


def full_read(index, ticker, questions, parts):
    rows = index._db.execute("SELECT id FROM chunks WHERE ticker = ? ORDER BY page_start, id",
                             (ticker,)).fetchall()
    passages = [index.get(i) for (i,) in rows]
    size = -(-len(passages) // parts)
    jobs = [(passages[a:a + size], questions[b:b + 27]) for b in range(0, len(questions), 27)
            for a in range(0, len(passages), size)]
    started = time.time()
    with ThreadPoolExecutor(6) as pool:
        replies = [reply for reply, _ in pool.map(full.read, jobs)]
    print(len(jobs), "calls", round(time.time() - started), "seconds", flush=True)
    return {q["id"]: [p for r in replies for p in r.get(q["id"], [])] for q in questions}


def missed(found, questions):
    return [q["id"] for q in questions if not full.hit(found[q["id"]], q["evidence"])]


if __name__ == "__main__":
    name, ticker, parts = {"tsm": ("tsm_20f_2025", "TSM", 12),
                           "wmt": ("wmt_10k_2026", "WMT", 6)}[sys.argv[1]]
    spec, index = load(name)
    questions = [{**q, "evidence": q["evidence"] or WALMART_TABLES.get(q["id"], [])}
                 for q in spec["questions"] if q.get("answer_in") != "borderline"]
    questions += [q for q in load("tables")[0]["questions"] if q["ticker"] == ticker]
    answered = [q for q in questions if q["evidence"]]
    absent = [q["id"] for q in questions if not q["evidence"]]
    runs = {"first": full_read(index, ticker, questions, parts)}
    if ticker == "WMT":
        runs["again"] = full_read(index, ticker, questions, parts)
        asked = "\n".join(f"{q['id']}: {q['question']}" for q in questions)
        new = {q["id"]: q["question"]
               for q in model.ask("You rewrite questions.", REWORD + asked, REWORDED)["questions"]}
        runs["reworded"] = full_read(
            index, ticker, [{**q, "question": new[q["id"]]} for q in questions], parts)
    for label, found in runs.items():
        gone = missed(found, answered)
        print(f"{label}: {len(answered) - len(gone)}/{len(answered)} missed {gone}; "
              f"absent questions given passages: {[i for i in absent if found[i]]}; "
              f"{sum(map(len, found.values())) / len(found):.1f} passages each")
    for label in list(runs)[1:]:
        one, two = ({i: {p.id for p in ps} for i, ps in runs[r].items()} for r in ("first", label))
        same = sum(one[i] == two[i] for i in one)
        shared = sum(len(one[i] & two[i]) for i in one) / sum(len(one[i] | two[i]) for i in one)
        print(f"first and {label}: same passages for {same}/{len(one)}; {shared:.0%} shared")
    (ROOT / f"data/full-read-{ticker.lower()}.json").write_text(json.dumps(
        {r: {i: [p.id for p in ps] for i, ps in f.items()} for r, f in runs.items()}))
    if ticker == "TSM":
        saved = json.loads((ROOT / f"data/reranked-{name}-semantic.json").read_text())["results"]
        scores = json.loads((ROOT / "data/find-tables.json").read_text())
        local = {i: [index.get(p) for p, s in r["ranking"] if s > 0] for i, r in saved.items()}
        local |= {i: [index.get(int(p)) for p, s in r.items() if s > 0] for i, r in scores.items()}
        print("local missed", missed(local, answered))
