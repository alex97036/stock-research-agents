"""Build and read the database of quarterly figures.

SEC_EDGAR_USER_AGENT="name contact" python -m stock_research.history build --tickers NVDA AMD
python -m stock_research.history show --ticker NVDA --as-of 2026-12-18
"""

from __future__ import annotations

import argparse
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ..experts import model
from ..rag.edgar import ciks, company_facts
from .measures import markdown, measures
from .store import connect, save_company, save_prices

_SINCE = "2007-01-01"  # SEC's structured figures reach back to about then


def _build(args: argparse.Namespace) -> None:
    folder = args.data / "facts"
    known = ciks(folder)
    tickers = args.tickers
    for given in list(tickers or []):  # TICKER=CIK for a company SEC no longer lists
        if "=" in given:
            ticker, number = given.split("=")
            known[ticker] = int(number)
            tickers[tickers.index(given)] = ticker
    if not tickers:  # every company whose figures are already on this computer
        saved = {int(p.stem[3:]) for p in folder.glob("CIK*.json")}
        tickers = list({cik: t for t, cik in reversed(known.items()) if cik in saved}.values())
    con = connect(args.db)
    failed = []
    with ThreadPoolExecutor(3) as pool:
        asked = {t: pool.submit(model.price_history, t, _SINCE) for t in tickers}
        for ticker, prices in asked.items():
            try:
                company = company_facts(known[ticker], folder, args.as_of)
                count = save_company(con, ticker, known[ticker], company)
                closes, splits = prices.result()
                save_prices(con, ticker, closes, splits)
                print(f"{ticker}: {count} quarters, {len(closes)} daily prices")
            except (KeyError, ValueError, LookupError, RuntimeError, OSError) as error:
                failed.append(ticker)
                print(f"{ticker} is incomplete: {error!r}", file=sys.stderr)
    if failed:
        sys.exit(f"Incomplete: {', '.join(failed)}")


def _show(args: argparse.Namespace) -> None:
    print(markdown(args.ticker, args.as_of, measures(connect(args.db), args.ticker, args.as_of)))


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m stock_research.history")
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--db", type=Path, default=Path("data/history.sqlite"))
    commands = parser.add_subparsers(required=True)
    build = commands.add_parser("build", help="read SEC figures and share prices")
    build.add_argument("--tickers", nargs="*", help="default: every company already downloaded; TICKER=CIK for a delisted one")
    build.add_argument("--as-of", default="", help="download again files older than this day")
    build.set_defaults(run=_build)
    show = commands.add_parser("show", help="print one company's quarters")
    show.add_argument("--ticker", required=True)
    show.add_argument("--as-of", required=True, help="YYYY-MM-DD; later filings are ignored")
    show.set_defaults(run=_show)
    args = parser.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()
