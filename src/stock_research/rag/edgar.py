"""Download a company's filings from SEC EDGAR, with the metadata citations need."""

from __future__ import annotations

import json
import os
import urllib.request
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path

_SUBMISSIONS = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
_FACTS = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
_TICKERS = "https://www.sec.gov/files/company_tickers.json"
_OLDER = "https://data.sec.gov/submissions/{name}"
_DOCUMENT = "https://www.sec.gov/Archives/edgar/data/{cik}/{accession}/{document}"


@dataclass(frozen=True)
class Filing:
    ticker: str
    cik: int
    form: str
    accession: str
    filed: str  # YYYY-MM-DD: when the market could first read it
    period: str  # YYYY-MM-DD: the period it reports on
    url: str


def _get(url: str) -> bytes:
    agent = os.getenv("SEC_EDGAR_USER_AGENT", "").strip()
    if not agent:
        raise RuntimeError("Set SEC_EDGAR_USER_AGENT to a name and contact address")
    request = urllib.request.Request(url, headers={"User-Agent": agent})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read()


def latest_filing(submissions: dict, ticker: str, form: str, as_of: str) -> Filing:
    """The newest ``form`` filed on or before ``as_of``, so no later filing leaks in."""
    recent = submissions["filings"]["recent"]
    cik = int(submissions["cik"])
    rows = zip(recent["form"], recent["filingDate"], recent["reportDate"],
               recent["accessionNumber"], recent["primaryDocument"], strict=True)
    found = [row for row in rows if row[0] == form and row[1] <= as_of]
    if not found:
        raise LookupError(f"No {form} for {ticker} filed on or before {as_of}")
    _, filed, period, accession, document = max(found, key=lambda row: row[1])
    url = _DOCUMENT.format(cik=cik, accession=accession.replace("-", ""), document=document)
    return Filing(ticker, cik, form, accession, filed, period, url)


def submissions(cik: int) -> dict:
    """SEC's list of a company's filings. The first page holds only about the latest thousand;
    older ones are on further pages, which are added so that a past date finds its reports."""
    found = json.loads(_get(_SUBMISSIONS.format(cik=cik)))
    return with_older(found, lambda name: json.loads(_get(_OLDER.format(name=name))))


def with_older(found: dict, page: Callable[[str], dict]) -> dict:
    recent = found["filings"]["recent"]
    for extra in found["filings"].get("files", []):
        older = page(extra["name"])
        for key, values in recent.items():
            values.extend(older.get(key, [""] * len(older["form"])))
    found["filings"]["files"] = []
    return found


def newest_report(filed: dict, ticker: str, as_of: str, folder: Path) -> Path:
    """The newest 10-Q or 10-K, whichever was filed later; a saved copy is reused."""
    found = []
    for form in ("10-K", "10-Q"):
        try:
            found.append(latest_filing(filed, ticker, form, as_of))
        except LookupError:
            continue
    if not found:
        raise LookupError(f"No 10-K or 10-Q for {ticker} filed on or before {as_of}")
    return _save(max(found, key=lambda f: f.filed), folder)


def _save(filing: Filing, folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{filing.ticker}-{filing.form}-{filing.accession}.html"
    if not path.exists():
        path.write_bytes(_get(filing.url))
    path.with_suffix(".json").write_text(json.dumps(asdict(filing), indent=2), encoding="utf-8")
    return path


def download(ticker: str, cik: int, form: str, as_of: str, folder: Path) -> tuple[Filing, Path]:
    """Save the filing's HTML and metadata under ``folder``; reuse a saved copy."""
    filing = latest_filing(submissions(cik), ticker, form, as_of)
    return filing, _save(filing, folder)


def ciks(folder: Path) -> dict[str, int]:
    """SEC's company number for every listed ticker."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "company_tickers.json"
    if not path.exists():
        path.write_bytes(_get(_TICKERS))
    return {row["ticker"]: row["cik_str"]
            for row in json.loads(path.read_text(encoding="utf-8")).values()}


def company_facts(cik: int, folder: Path, as_of: str) -> dict:
    """Every figure the company has tagged in its filings; a copy saved by ``as_of`` is renewed."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"CIK{cik:010d}.json"
    if not path.exists() or str(date.fromtimestamp(path.stat().st_mtime)) <= as_of:
        path.write_bytes(_get(_FACTS.format(cik=cik)))
    return json.loads(path.read_text(encoding="utf-8"))
