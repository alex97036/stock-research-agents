"""Berkshire's large purchases and sales, and what the filings showed at each.

python -m stock_research.berkshire
python -m stock_research.berkshire --read   # the filings at the largest decisions; uses ChatGPT
"""

from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path

from .actions import events, record, summary
from .thirteenf import holdings, positions


def _read(args: argparse.Namespace) -> None:
    from ..experts import model
    from ..rag.embedding import embed_documents, embed_query
    from ..rag.index import FilingIndex
    from .reading import answer, search

    plan = json.loads((args.out / "reading-plan.json").read_text())
    path = args.out / "reading.json"
    saved = json.loads(path.read_text()) if path.exists() else {}
    index = FilingIndex(args.data / "filings.sqlite", embed_documents, embed_query)
    search(index, plan, saved, path)
    model.usage_log = args.out / "usage.jsonl"
    answer(model.ask, index, saved, path)


def _blind(args: argparse.Namespace) -> None:
    from .blind_run import PILOT, leaks, run_case, score

    cases = json.loads((args.out / "blind-cases.json").read_text())
    out = Path("runs/blind")
    if args.blind_score:
        results = [json.loads(p.read_text()) for p in sorted(out.glob("C*/judgments.json"))]
        if len(results) < len(cases):
            raise SystemExit(f"{len(results)} of {len(cases)} cases are done; score at the end")
        made = score(results)
        (out / "score.json").write_text(json.dumps(made, indent=1, ensure_ascii=False))
        print(json.dumps(made, indent=1, ensure_ascii=False))
        return
    chosen = (PILOT if args.blind == "pilot" else cases if args.blind == "all"
              else [c for c in cases if c["case"] in args.blind.split(",")])
    for case in chosen:
        path = run_case(case, args.data, out / ("pilot" if case["case"].startswith("P") else ""))
        done = json.loads(path.read_text())
        slipped = leaks(done, (path.parent / "sent.txt").read_text())
        print(case["case"], case["ticker"], "done", "names reached the model: " + ", ".join(slipped)
              if slipped else "no name reached the model", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m stock_research.berkshire")
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--out", type=Path, default=Path("runs/berkshire"))
    parser.add_argument("--read", action="store_true",
                        help="ask the fixed questions of the filing behind each large decision")
    parser.add_argument("--blind", help="run blind-test cases: ids such as C01,C02, all, or pilot")
    parser.add_argument("--blind-score", action="store_true", help="score the finished blind test")
    args = parser.parse_args()
    if args.blind or args.blind_score:
        _blind(args)
        return
    if args.read:
        _read(args)
        return
    folder = args.data / "berkshire"
    names = json.loads((folder / "companies.json").read_text())
    special: dict[str, dict[str, str]] = {}
    for key, why in names["_special"].items():
        ticker, end = key.split()
        special.setdefault(ticker, {})[end] = why
    made = holdings(folder)
    held = positions(made, {k: v for k, v in names.items() if not k.startswith("_")})
    con = sqlite3.connect(args.data / "history.sqlite")
    records = [record(con, e) for e in events(held, sorted(made), con, special)]
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "events.json").write_text(json.dumps(records, indent=1), encoding="utf-8")
    table = summary(records)
    (args.out / "summary.json").write_text(json.dumps(table, indent=1), encoding="utf-8")
    for test, groups in table.items():
        print(test, "  ".join(f"{g}: {n}/{d}" for g, (n, d) in sorted(groups.items())))


if __name__ == "__main__":
    main()
