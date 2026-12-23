"""Draw figures at random and show the rows of the original filings that contain them.

The label printed beside each figure has to be read by a person: this only finds the number.

SEC_EDGAR_USER_AGENT="name contact" python evals/history/spot_check.py --seed 20261223 --count 60
"""

import argparse
import json
import random
import re
import sqlite3
import time
import warnings
from functools import cache
from pathlib import Path

from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning

from stock_research.rag import edgar

NUMBER = re.compile(r"\$?\s*\(?-?\$?\s*(\d[\d,]*(?:\.\d+)?)\s*\)?")


@cache
def documents(cik: int) -> dict[str, str]:
    """Main document of each filing, by accession number, older filings included."""
    filings = edgar.submissions(cik)["filings"]
    parts = [filings["recent"]]
    for file in filings["files"]:
        time.sleep(0.15)  # SEC allows ten requests a second
        parts.append(json.loads(edgar._get(f"https://data.sec.gov/submissions/{file['name']}")))
    return {a: d for p in parts
            for a, d in zip(p["accessionNumber"], p["primaryDocument"], strict=True)}


def rows_with(page: bytes, value: float) -> list[str]:
    """Labels of the table rows that show ``value``, whole or in thousands or millions."""
    wanted = {round(abs(value) / scale, 3) for scale in (1, 1e3, 1e6)}
    found = []
    for row in BeautifulSoup(page, "lxml").find_all("tr"):
        cells = [c.get_text(" ", strip=True) for c in row.find_all(["td", "th"])]
        numbers = {float(m[1].replace(",", "")) for c in cells if (m := NUMBER.fullmatch(c))}
        label = next((c for c in cells if re.search("[A-Za-z]", c)), None)
        if label and wanted & numbers:
            found.append(label[:70])
    return list(dict.fromkeys(found))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--folder", type=Path, default=Path("data/spot-check"))
    args = parser.parse_args()
    args.folder.mkdir(parents=True, exist_ok=True)
    warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)
    rows = sqlite3.connect("data/history.sqlite").execute(
        "SELECT ticker, cik, item, end, value, accession FROM quarters JOIN companies "
        "USING (ticker) WHERE how = 'reported' AND value != 0 "
        "ORDER BY ticker, item, end, known_on").fetchall()
    for ticker, cik, item, end, value, accession in random.Random(args.seed).sample(
            rows, args.count):
        path = args.folder / f"{accession}.html"
        if not path.exists():
            path.write_bytes(edgar._get(edgar._DOCUMENT.format(
                cik=cik, accession=accession.replace("-", ""),
                document=documents(cik)[accession])))
            time.sleep(0.15)
        labels = rows_with(path.read_bytes(), value)
        print(f"{ticker} {item} {end} {value / 1e6:,.3f}: "
              + (" | ".join(labels) or f"NOT IN A TABLE of {accession}"))


if __name__ == "__main__":
    main()
