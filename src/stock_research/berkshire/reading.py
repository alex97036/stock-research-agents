"""Eight fixed questions put to the filing that was public at each of Berkshire's decisions.

Passages are found by the local search; a cloud model answers from them with quotations that a
program checks. Every step is saved, so a stopped run goes on where it stopped.
"""

from __future__ import annotations

import json
from pathlib import Path

from ..experts import engine
from ..experts.engine import Ask, Principle, Reader
from ..rag.find import find
from ..rag.index import FilingIndex

QUESTIONS = (
    "What does management say about expected demand or the outlook for coming periods?",
    "Which problems or adverse factors does the report say affected results in the latest period?",
    ("Did the company announce or complete a large acquisition, sale of a business or "
    "restructuring?"),
    "Were share repurchases or dividends increased, reduced or suspended?",
    "Did the company report new or larger lawsuits, regulatory actions, investigations or fines?",
    "Did senior management change, or was a change announced?",
    "What does the report say about competition or pressure on prices?",
    "Did the company take on much more debt, or mention concerns about liquidity or funding?",
)
READER = Reader(id="reader", letter="R", role="You read a company's filing for a researcher and "
                "report only what it states.",
                principles=(Principle("filing", "What the filing states", "Report what it says.", ()),))


def questions() -> list[dict]:
    return [{"id": f"R{n}", "principle": "filing", "question": q, "why": "", "core": True}
            for n, q in enumerate(QUESTIONS, 1)]


def report_kind(form: str) -> str:
    return "quarterly" if form == "10-Q" else "annual"


def search(index: FilingIndex, plan: list[dict], saved: dict, path: Path) -> None:
    """Passages for every question of every decision, by local search alone."""
    for p in plan:
        if not p["report"]:
            continue
        key = f"{p['kind']} {p['ticker']} {p['end']}"
        found = saved.setdefault(key, {"passages": {}, "answers": None})
        for q in questions():
            if q["id"] in found["passages"]:
                continue
            passages = find(index, q["question"], p["ticker"], p["end"],
                            report=report_kind(p["report"]["form"]))
            found["passages"][q["id"]] = [passage.id for _, passage in passages]
            path.write_text(json.dumps(saved, indent=1), encoding="utf-8")
            print(key, q["id"], len(passages), flush=True)


def answer(ask: Ask, index: FilingIndex, saved: dict, path: Path) -> None:
    """One call per decision answers its eight questions."""
    engine.BATCH = len(QUESTIONS)
    for key, found in saved.items():
        if found["answers"] is not None:
            continue
        passages = {id: [index.get(n) for n in ids] for id, ids in found["passages"].items()}
        found["answers"], _ = READER.answer_questions(ask, questions(), passages)
        path.write_text(json.dumps(saved, indent=1), encoding="utf-8")
        print(key, "answered", flush=True)
