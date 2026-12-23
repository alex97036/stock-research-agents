"""Study one company whose annual report is already indexed, with one expert or with several.

SEC_EDGAR_USER_AGENT="name contact" python -m stock_research.experts panel \\
    --ticker WMT --as-of 2026-12-18

Every step is saved. A run that stopped, for instance because the ChatGPT plan's limit was reached,
goes on with --resume and its folder.
"""

from __future__ import annotations

import argparse
import json
import time
from datetime import datetime
from pathlib import Path

from ..rag.chunking import chunk_blocks, read_blocks
from ..rag.edgar import ciks, download
from ..rag.embedding import embed_documents, embed_query
from ..rag.index import FilingIndex
from . import contrarian, latest, model, panel, panel_report, snapshot, trading, trend
from .buffett import EXPERT as BUFFETT
from .case import Case, add_comparisons, open_case
from .report import figures_used, to_markdown
from .research import Research, write_json


def _filings(research: Research) -> list[str]:
    return [f"{p.form} {p.accession}（截至 {p.period}）"
            for p in (*research.filing[:1], *research.quarterly[:1])]


def margin_text(case: Case) -> str | None:
    """What the program says under margin of safety: the fair price, then the own usual multiple."""
    price = case.snap.price
    if not price:
        return None
    median = case.sheet.facts.get("S17")
    own = price.against_own(median.values[max(median.values)] if median else None)
    return f"{price.explain()}{own}"


def run_buffett(args: argparse.Namespace, case: Case, research: Research, folder: Path) -> None:
    started, sheet = time.time(), case.sheet
    research.ask_for(BUFFETT, lambda asked: BUFFETT.plan_questions(model.ask, sheet, asked),
                     max(sheet.year_ends))
    answers = [a for a in research.look_up((BUFFETT,)) if a["id"][0] in (BUFFETT.letter, latest.LETTER)]
    add_comparisons(case, model.ask, research, args.data, args.peers)
    opinion, problems, rounds, split = BUFFETT.judge_again(
        model.ask, panel.TIMES if args.thorough else 1, sheet, answers, case.decided, case.background)
    if margin := margin_text(case):
        panel.explain_margin(opinion, margin)
    record = {
        "expert_id": BUFFETT.id, "ticker": case.ticker, "analysis_date": case.as_of,
        "model": model.MODEL, "price_day": case.price_day, "filings": _filings(research),
        "opinion": opinion, "problems": problems, "answers": answers,
        "figures": figures_used(json.dumps(opinion), sheet), "fact_sheet": sheet.for_model(),
        "rounds": {"answers": research.saved["answer_rounds"], "opinion": rounds},
        "peers": case.chosen, "peers_used": [p.ticker for p in case.peers],
        "decided": case.decided, "not_unanimous": split, "unconfirmed": case.unconfirmed,
        "seconds": round(time.time() - started),
    }
    write_json(folder / "buffett.json", record)
    (folder / "buffett.md").write_text(
        to_markdown(BUFFETT, record, sheet, case.peers, case.tests, case.valuation,
                    snapshot.markdown(case.snap)), encoding="utf-8")
    print(f"{folder}/buffett.md, {record['seconds']} seconds, {len(problems)} problems left")


def run_panel(args: argparse.Namespace, case: Case, research: Research, folder: Path) -> None:
    started = time.time()
    chosen = [id for id in panel.TITLES if id in args.experts.split(",")]
    experts = tuple(panel.EXPERTS[id] for id in chosen if id in panel.EXPERTS)
    path = folder / "panel.json"
    state = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if state and state["experts"] != chosen:
        raise SystemExit(f"This run was started with {','.join(state['experts'])}")

    for expert in experts:
        research.ask_for(expert, lambda asked, expert=expert: expert.plan_questions(
            model.ask, case.sheet, asked), max(case.sheet.year_ends))
    research.look_up(experts)
    add_comparisons(case, model.ask, research, args.data, args.peers)
    case.snap.sheet.facts |= trend.figures(closes := model.closes(case.ticker, case.as_of))
    decided = case.decided | {"market_agrees": trend.verdict(closes)}
    state |= {"ticker": case.ticker, "analysis_date": case.as_of, "experts": chosen,
              "decided": decided, "times": panel.TIMES if args.thorough else 1}

    def look_further(views: dict[str, dict]) -> list[dict]:
        research.ask_for(contrarian.READER, lambda asked: contrarian.plan(
            model.ask, case.sheet, views, research.answers))
        return research.look_up((contrarian.READER,), read_whole=False)

    run_folder = folder / "tradingagents"
    panel.discuss(model.ask, panel.Material(
        case.sheet, case.background, decided,
        look_up=lambda: [a for a in research.answers if a["id"][0] != contrarian.READER.letter],
        look_further=look_further,
        run_tradingagents=lambda: model.tradingagents(case.ticker, case.as_of, run_folder),
        times=panel.TIMES if args.thorough else 1),
        chosen, state, lambda: write_json(path, state),
        margin_text(case))
    if trading.ID in chosen:
        calls = [json.loads(line) for line in
                 (run_folder / "tools.jsonl").read_text(encoding="utf-8").splitlines()]
        state["trading_checks"] = trading.check_run(state["runs"][trading.ID], calls)
    write_json(path, state)
    (folder / "panel.md").write_text(panel_report.to_markdown(
        case, state, research.answers, _filings(research), model.MODEL,
        model.usage_so_far()), encoding="utf-8")
    print(f"{folder}/panel.md, {time.time() - started:.0f} seconds")


def add_quarterly(index: FilingIndex, ticker: str, as_of: str, data: Path) -> None:
    """Index the newest quarterly report unless it already is; this needs no cloud model."""
    try:
        filing, path = download(ticker, ciks(data / "facts")[ticker], "10-Q", as_of,
                                data / "filings")
    except LookupError:
        return  # such as a foreign company, which files none
    if not index.has(filing.accession):
        index.add(filing, chunk_blocks(read_blocks(path.read_bytes())))


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m stock_research.experts")
    parser.add_argument("command", choices=("buffett", "panel"))
    parser.add_argument("--ticker", required=True)
    parser.add_argument("--peers", help="tickers to compare with, such as PEP,KDP; "
                        "chosen from the annual report when left out")
    parser.add_argument("--as-of", required=True, help="YYYY-MM-DD; later filings are ignored")
    parser.add_argument("--experts", default=",".join(panel.TITLES),
                        help="for panel: at least two of " + ", ".join(panel.TITLES))
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--out", type=Path, default=Path("runs/experts"))
    parser.add_argument("--thorough", action="store_true",
                        help="read, answer and judge more than once; about twice the usage")
    parser.add_argument("--fresh", action="store_true",
                        help="do not reuse answers an earlier run found in the same annual report")
    parser.add_argument("--resume", type=Path, help="folder of a run that stopped part-way")
    args = parser.parse_args()
    named = set(args.experts.split(","))
    if not named <= set(panel.TITLES) or len(named) < 2:
        parser.error("--experts needs at least two of " + ", ".join(panel.TITLES))

    folder = args.resume or (
        args.out / f"{args.ticker}-{args.as_of}-{datetime.now():%Y%m%d-%H%M%S}")
    index = FilingIndex(args.data / "filings.sqlite", embed_documents, embed_query)
    case = open_case(args.ticker, args.as_of, args.data)
    add_quarterly(index, args.ticker, args.as_of, args.data)
    folder.mkdir(parents=True, exist_ok=True)
    research = Research(folder / "search.json", model.ask, index, args.ticker, args.as_of,
                        args.thorough)
    model.usage_log = folder / "usage.jsonl"
    letters = "".join(e.letter for e in panel.EXPERTS.values())
    if not args.fresh and (earlier := research.reuse(
            [f for f in args.out.glob(f"{args.ticker}-*") if f != folder], letters)):
        print(f"Answers from the same annual report are reused from {earlier}")
    try:
        {"buffett": run_buffett, "panel": run_panel}[args.command](args, case, research, folder)
    except BaseException as error:
        told = f"Stopped. What is done is kept; go on with --resume {folder}"
        if isinstance(error, RuntimeError):  # such as the plan's limit, which needs no traceback
            raise SystemExit(f"{error}\n{told}") from error
        print(told)
        raise


if __name__ == "__main__":
    main()
