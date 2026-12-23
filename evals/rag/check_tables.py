"""Check the table reader against the dates filers attach to each number in their tables.

Every tagged number must appear, and the year in its column name must be its period's year.
Opening balances are counted apart: they carry the previous year's closing date by design.
Run: .venv/bin/python evals/rag/check_tables.py
"""

from __future__ import annotations

import re
import warnings
from collections import Counter

from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning
from run import ROOT

from stock_research.rag.tables import table_lines

_OPENING = re.compile(r"beginning|opening|balance", re.IGNORECASE)


def main() -> None:
    warnings.simplefilter("ignore", XMLParsedAsHTMLWarning)
    for path in sorted((ROOT / "data/filings").glob("*.html")):
        soup = BeautifulSoup(path.read_bytes(), "lxml")
        ends = {c["id"]: c.find(["xbrli:enddate", "xbrli:instant"]).get_text().strip()[:4]
                for c in soup.find_all("xbrli:context")}
        for hidden in soup.find_all("ix:header"):
            hidden.decompose()
        counts: Counter[str] = Counter()
        problems = []
        for number, table in enumerate(soup.find_all("table")):
            lines = table_lines(table)
            for fact in table.find_all("ix:nonfraction"):
                value = fact.get_text().strip()
                if not re.search(r"\d", value):
                    continue
                exact = re.compile(rf"(?<![\d,.]){re.escape(value)}(?![\d,]|\.\d)")
                parts = [(line, part) for line in lines for part in re.split(r"; |: ", line)
                         if exact.search(part)]
                years = [re.findall(r"\b20\d\d\b", part) for _, part in parts]
                if not parts:
                    kind = "missing"
                elif any(ends[fact["contextref"]] in found for found in years):
                    kind = "year agrees"
                elif not all(years):
                    kind = "no year in column name"
                elif any(_OPENING.search(line) for line, _ in parts):
                    kind = "opening balance"
                else:
                    kind = "year differs"
                counts[kind] += 1
                if kind in ("missing", "year differs"):
                    problems.append((number, value, ends[fact["contextref"]], parts[:1]))
        print(path.name, dict(counts))
        for problem in problems[:12]:
            print("  ", *problem)


if __name__ == "__main__":
    main()
