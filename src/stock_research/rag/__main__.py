"""Build the index, or ask it a question.

python -m stock_research.rag build --ticker NVDA --cik 1045810 --as-of 2026-12-18
python -m stock_research.rag ask "How long are lead times?" --ticker NVDA --as-of 2026-12-18
"""

from __future__ import annotations

import argparse
from pathlib import Path

from .chunking import chunk_blocks, read_blocks
from .edgar import Filing, download
from .embedding import embed_documents, embed_query
from .find import find
from .index import FilingIndex


def add_filing(index: FilingIndex, ticker: str, cik: int, form: str, as_of: str,
               folder: Path) -> tuple[Filing, int]:
    """Download the newest ``form`` and index it; returns it and its number of passages."""
    filing, path = download(ticker, cik, form, as_of, folder)
    chunks = chunk_blocks(read_blocks(path.read_bytes()))
    index.add(filing, chunks)
    return filing, len(chunks)


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m stock_research.rag")
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("build", help="download and index the latest filing")
    build.add_argument("--cik", type=int, required=True)
    build.add_argument("--form", default="10-K")
    ask = commands.add_parser("ask", help="show the passages that best match a question")
    ask.add_argument("question")
    ask.add_argument("--mode", choices=("keyword", "semantic", "hybrid"), default="semantic")
    ask.add_argument("--report", choices=("annual", "quarterly"), default="annual")
    ask.add_argument("--rerank", action="store_true",
                     help="show every passage the local model says has an answer (about 20 seconds)")
    ask.add_argument("--limit", type=int, default=5)
    for command in (build, ask):
        command.add_argument("--ticker", required=True)
        command.add_argument("--as-of", required=True, help="YYYY-MM-DD; later filings are ignored")
        command.add_argument("--data", type=Path, default=Path("data"))
    args = parser.parse_args()

    args.data.mkdir(parents=True, exist_ok=True)
    index = FilingIndex(args.data / "filings.sqlite", embed_documents, embed_query)
    if args.command == "build":
        filing, count = add_filing(index, args.ticker, args.cik, args.form, args.as_of,
                                   args.data / "filings")
        print(f"{filing.ticker} {filing.form} filed {filing.filed}: {count} passages")
        return
    if args.rerank:
        found = [p for _, p in find(index, args.question, args.ticker, args.as_of,
                                    report=args.report)]
        if not found:
            print("Not found in this filing.")
    else:
        found = index.search(args.question, args.ticker, args.as_of, args.mode, args.limit,
                             report=args.report)
    for p in found:
        print(f"[{p.id}] {p.ticker} {p.form} {p.period}, Item {p.item}, page {p.page_start}"
              f"\n{p.heading}\n{p.text}\n{p.url}\n")


if __name__ == "__main__":
    main()
