"""Run the blind test laid down in docs/blind-test.md, one case at a time, and score it.

Each case keeps its own folder, so a run stopped by the ChatGPT plan's limit goes on where it
stopped. Results are only worked out by ``score`` once every case is done.
"""

from __future__ import annotations

import json
from pathlib import Path

from ..experts import model, peers
from ..experts.buffett import BEFORE, CAPITAL_RETURNS
from ..experts.buffett import EXPERT as NEW
from ..experts.case import add_comparisons, open_case
from ..experts.engine import TEXT, one_of, shape, show_answers
from ..experts.research import Research, write_json
from ..rag.chunking import chunk_blocks, read_blocks
from ..rag.edgar import ciks, download, submissions
from ..rag.embedding import embed_documents, embed_query
from ..rag.index import FilingIndex
from .blinding import SHORT, Blind

TIMES = 2  # judgments by each version of the rules
SCORE = {"favorable": 1, "neutral": 0, "unfavorable": -1}
PROGRAM = {"低估": 1, "高估": -1}  # any other verdict on the price scores 0
_PROBE = {"title": "Guess", **shape(company=TEXT, ticker=TEXT,
                                    confidence=one_of("low", "medium", "high"), why=TEXT)}


def _cik(ticker: str, data: Path) -> int:
    named = json.loads((data / "berkshire" / "companies.json").read_text())
    for key, value in named.items():
        if not key.startswith("_") and value[0] == ticker and len(value) > 1:
            return value[1]
    return ciks(data / "facts")[ticker]


def _index(index: FilingIndex, ticker: str, cik: int, as_of: str, data: Path) -> None:
    for form in ("10-K", "10-Q"):
        try:
            filing, path = download(ticker, cik, form, as_of, data / "filings")
        except LookupError:
            continue
        if not index.has(filing.accession):
            index.add(filing, chunk_blocks(read_blocks(path.read_bytes())))


def _names(ticker: str, cik: int) -> list[str]:
    found = submissions(cik)
    return [found["name"], *(n["name"] for n in found.get("formerNames", [])),
            *SHORT.get(ticker, [])]


def run_case(case: dict, data: Path, out: Path) -> Path:
    ticker, as_of = case["ticker"], case["as_of"]
    folder = out / f"{case['case']}-{ticker}-{as_of}"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "judgments.json"
    done = json.loads(path.read_text()) if path.exists() else {"case": case}
    model.usage_log = folder / "usage.jsonl"
    cik = _cik(ticker, data)
    index = FilingIndex(data / "filings.sqlite", embed_documents, embed_query)
    _index(index, ticker, cik, as_of, data)
    opened = open_case(ticker, as_of, data)

    blind = Blind()
    blind.add("Co", _names(ticker, cik), ticker)
    research = Research(folder / "search.json", model.ask, index, ticker, as_of)
    if "peers" not in research.saved:  # the only call that sees the name; it only picks peers
        research.saved["peers"] = peers.choose(model.ask, ticker, research.filing,
                                               ciks(data / "facts"))
        research.save()
    for n, peer in enumerate(research.saved["peers"], 1):
        blind.add(f"Peer{n}", [peer["name"], *SHORT.get(peer["ticker"], [])], peer["ticker"])
    hidden: list[str] = []
    ask = blind.wrap(model.ask, hidden)
    research._ask = ask
    year = max(opened.sheet.year_ends)
    research.ask_for(NEW, lambda asked: NEW.plan_questions(ask, opened.sheet, asked), year)
    answers = [a for a in research.look_up((NEW,), read_whole=False)
               if a["id"][0] in (NEW.letter, "U")]
    add_comparisons(opened, ask, research, data, None)
    before = [a for a in answers if a["question"] != CAPITAL_RETURNS.format(year=year)]

    for key, expert, given in (("new", NEW, answers), ("before", BEFORE, before)):
        made = done.setdefault(key, [])
        while len(made) < TIMES:
            opinion, problems, rounds = expert.judge(ask, opened.sheet, given, opened.decided,
                                                     opened.background)
            made.append({"opinion": opinion, "problems": problems, "rounds": rounds})
            write_json(path, done)
    if "probe" not in done:
        prompt = blind.hide(
            f"Figures:\n{opened.sheet.for_model()}\n\n{opened.background}\n\n"
            f"Answers from its filings:\n{show_answers(answers)}\n\nNames in square brackets, such "
            "as [Co-1], hide real names. From this material alone, which listed company is "
            "this? Give your best guess even if unsure.")
        hidden.append(prompt)
        done["probe"] = model.ask("You identify companies from their filings.", prompt, _PROBE)
    done["price"] = opened.snap.price.verdict() if opened.snap.price else None
    done["names"] = _names(ticker, cik)
    write_json(path, done)
    (folder / "sent.txt").write_text("\n\n=====\n\n".join(hidden), encoding="utf-8")
    return path


PILOT = [  # two of the decisions read before the rules changed; they do not count
    {"case": "P1", "ticker": "BAC", "kind": "buy", "as_of": "2018-06-30",
     "decided_by": "2018-09-30", "period": "2013-2019"},
    {"case": "P2", "ticker": "DAL", "kind": "sell", "as_of": "2020-03-31",
     "decided_by": "2020-06-30", "period": "2020-2025"},
]


def leaks(done: dict, sent: str) -> list[str]:
    """Names of the company that reached the model all the same."""
    check = Blind()
    check.add("Co", done["names"], done["case"]["ticker"])
    return check.found(sent)


def identified(done: dict) -> bool:
    guess = done["probe"]
    if guess["ticker"].strip().upper() == done["case"]["ticker"]:
        return True
    said = guess["company"].lower()
    return any(name.lower() in said or said in name.lower()
               for name in done["names"] if len(name) >= 4 and len(said) >= 4)


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def score(results: list[dict]) -> dict:
    """Every measure of docs/blind-test.md; ``insufficient_data`` is left out of the averages."""
    def case_score(done: dict, key: str) -> float | None:
        kept = [SCORE[j["opinion"]["stance"]] for j in done[key]
                if j["opinion"]["stance"] in SCORE]
        return _mean(kept)

    def gap(rows: list[dict], value) -> float | None:
        by = {k: [v for r in rows if r["case"]["kind"] == k and (v := value(r)) is not None]
              for k in ("buy", "sell", "hold")}
        buy, sell = _mean(by["buy"]), _mean(by["sell"])
        return None if buy is None or sell is None else buy - sell

    def differ(a: list[dict], b: list[dict]) -> int:
        return sum(x["opinion"]["stance"] != y["opinion"]["stance"] for x, y in zip(a, b))

    made = {
        "new": gap(results, lambda r: case_score(r, "new")),
        "before": gap(results, lambda r: case_score(r, "before")),
        "program": gap(results, lambda r: PROGRAM.get(r["price"], 0) if r["price"] else None),
        "hold_new": _mean([s for r in results if r["case"]["kind"] == "hold"
                           and (s := case_score(r, "new")) is not None]),
        "repeat_changes": sum(differ(r[k][:1], r[k][1:2]) for r in results for k in ("new", "before")),
        "version_changes": sum(differ(r["new"][i:i + 1], r["before"][i:i + 1])
                               for r in results for i in range(TIMES)),
        "insufficient": sum(j["opinion"]["stance"] == "insufficient_data"
                            for r in results for k in ("new", "before") for j in r[k]),
        "identified": sum(identified(r) for r in results), "cases": len(results),
    }
    unknown = [r for r in results if not identified(r)]
    made["new_unidentified"] = gap(unknown, lambda r: case_score(r, "new"))
    made["before_unidentified"] = gap(unknown, lambda r: case_score(r, "before"))
    new, before = made["new"], made["before"]
    if new is None or before is None:
        made["verdict"] = "無法計算"
    elif made["version_changes"] <= made["repeat_changes"]:
        made["verdict"] = "無法判定：新舊規則的差異不大於重跑的變動"
    else:
        made["verdict"] = ("新規則較佳" if new > 0 and new - before >= 0.5 else "新規則未較佳")
    return made
