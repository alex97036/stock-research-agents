"""A small database of what companies reported each quarter, and when it became known.

Rules and checks are written down in docs/history-database.md. No model is used.
"""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from datetime import date
from pathlib import Path
from statistics import median

from ..experts.current import BALANCES, FLOWS

# Older names of the same items follow the current ones; the first that has a quarter is used.
FLOW_TAGS = {
    **FLOWS,
    "revenue": [*FLOWS["revenue"], "SalesRevenueNet", "SalesRevenueGoodsNet"],
    "operating_cash": [*FLOWS["operating_cash"],
                       "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"],
    "tax": [*FLOWS["tax"], "IncomeTaxExpenseBenefitContinuingOperations"],
    "buybacks": ["PaymentsForRepurchaseOfCommonStock"],
    "dividends": ["PaymentsOfDividendsCommonStock", "PaymentsOfDividends"],
}
SHARE_TAGS = {"diluted_shares": ["WeightedAverageNumberOfDilutedSharesOutstanding"]}
BALANCE_TAGS = {
    **BALANCES,
    # Kept apart from cash, because some companies report only the sum.
    "cash_and_investments": ["CashCashEquivalentsAndShortTermInvestments"],
    "equity": ["StockholdersEquity",
               "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"],
}
_BEFORE_TAX = [f"IncomeLossFromContinuingOperationsBeforeIncomeTaxes{rest}" for rest in (
    "ExtraordinaryItemsNoncontrollingInterest",
    "MinorityInterestAndIncomeLossFromEquityMethodInvestments")]
_PAYMENTS = {"interest", "capex", "buybacks", "dividends"}
# Companies tag these by different names within one year, although they mean the same.
_ANY_NAME = {"interest", "capex"}
_FORMS = {"10-K", "10-Q", "10-K/A", "10-Q/A", "10-KT", "10-QT"}
_QUARTER = range(75, 126)  # days: some retailers have quarters of 12 and of 16 weeks

_SCHEMA = """
CREATE TABLE IF NOT EXISTS companies (ticker TEXT PRIMARY KEY, cik INTEGER, name TEXT);
CREATE TABLE IF NOT EXISTS reported (  -- as filed, every version
    ticker TEXT, item TEXT, tag TEXT, start TEXT, end TEXT, value REAL,
    form TEXT, filed TEXT, accession TEXT);
CREATE TABLE IF NOT EXISTS quarters (  -- a new row whenever a filing changes the figure
    ticker TEXT, item TEXT, end TEXT, known_on TEXT, value REAL,
    how TEXT CHECK (how IN ('reported', 'difference', 'yearly report')), tag TEXT, accession TEXT,
    PRIMARY KEY (ticker, item, end, known_on));
CREATE TABLE IF NOT EXISTS corrections (  -- slips in the filer's own tagging, put right here
    ticker TEXT, item TEXT, tag TEXT, start TEXT, end TEXT, accession TEXT, filed_as REAL,
    used REAL, why TEXT);
CREATE TABLE IF NOT EXISTS prices (  -- the price paid on that day, not restated for splits
    ticker TEXT, day TEXT, close REAL, PRIMARY KEY (ticker, day));
CREATE TABLE IF NOT EXISTS splits (ticker TEXT, day TEXT, ratio REAL, PRIMARY KEY (ticker, day));
CREATE INDEX IF NOT EXISTS reported_by_item ON reported (ticker, item, end);
"""


def connect(path: Path | str) -> sqlite3.Connection:
    con = sqlite3.connect(path)
    con.executescript(_SCHEMA)
    return con


def _days(start: str, end: str) -> int:
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def _by_quarter(rows: list[tuple], subtract: bool) -> dict[str, tuple[float, str, str]]:
    """Value, how it was found and its filing, by quarter end; ``rows`` are one tag's, oldest first.

    Each row is (start, end, value, accession, yearly); a balance has no start. A yearly report
    sometimes gives single quarters the wrong dates, so those count only where nothing else does.
    """
    first, last, spare = {}, {}, {}
    for start, end, value, accession, yearly in rows:
        if yearly and start is not None and _days(start, end) in _QUARTER:
            spare[end] = value, "yearly report", accession
            continue
        first.setdefault((start, end), value)
        last[start, end] = value, accession
    found: dict[str, tuple[float, str, str]] = {}
    spans = defaultdict(list)
    for (start, end), (value, accession) in last.items():
        if start is None or _days(start, end) in _QUARTER:
            found[end] = value, "reported", accession
        if start is not None:
            spans[start].append(end)
    if not subtract:
        return spare | found
    for start, ends in spans.items():
        for end in ends:
            if end in found or _days(start, end) <= _QUARTER[-1]:
                continue
            for before in ends:
                if before < end and _days(before, end) in _QUARTER:
                    whole, part = (start, end), (start, before)
                    a, b = last[whole][0], last[part][0]
                    # A corrected figure less an uncorrected one would be neither.
                    if (a != first[whole]) != (b != first[part]):
                        a, b = first[whole], first[part]
                    found[end] = a - b, "difference", last[whole][1]
    return spare | found


def _across(tagged: list[tuple[str, list[tuple]]], day: str,
            have: set[str]) -> dict[str, tuple[float, str, str, str]]:
    """Last quarters whose year and first nine months go by different names.

    The rest must be of the usual size, or the two names did not mean the same.
    """
    last = {}
    for tag, rows in reversed(tagged):
        for filed, start, end, value, accession, _ in rows:
            if filed <= day:
                last[start, end] = value, tag, accession
    found = {}
    for (start, end), (whole, tag, accession) in last.items():
        if end in have or not 330 <= _days(start, end) <= 380:
            continue
        for (other, before), (part, name, _) in last.items():
            if other == start and before < end and _days(before, end) in _QUARTER:
                usual = part * _days(before, end) / _days(start, before)
                if usual / 2 < whole - part < usual * 2:
                    found[end] = whole - part, "difference", f"{tag} - {name}", accession
    return found


def versions(tagged: list[tuple[str, list[tuple]]], subtract: bool = True,
             any_name: bool = False) -> list[tuple]:
    """Every value a quarter has had: (end, known_on, value, how, tag, accession).

    ``tagged`` holds, for each tag in order of preference, rows of (filed, start, end, value,
    accession, whether it is a yearly report).
    """
    tagged = [(tag, sorted(rows, key=lambda r: r[0])) for tag, rows in tagged]
    made, now, by_tag = [], {}, {}
    for day in sorted({r[0] for _, rows in tagged for r in rows}):
        for tag, rows in tagged:
            if any(r[0] == day for r in rows):
                by_tag[tag] = _by_quarter([r[1:] for r in rows if r[0] <= day], subtract)
        found = {}
        for spare in (True, False):  # the later ones win
            for tag, _ in reversed(tagged):
                found |= {end: (value, how, tag, accession)
                          for end, (value, how, accession) in by_tag.get(tag, {}).items()
                          if (how == "yearly report") == spare}
        if any_name:
            found |= _across(tagged, day, set(found))
        for end, (value, how, tag, accession) in found.items():
            if end not in now or now[end] != value:
                now[end] = value
                made.append((end, day, value, how, tag, accession))
    return made


def _scale(rows: list[dict]) -> list[tuple[dict, float, str]]:
    """Shares given in thousands or millions as if they were whole; changes ``rows``."""
    slips = []
    usual = median(r["val"] for r in rows) if rows else 0
    for r in rows:
        for scale in (1e3, 1e6):
            if 0 < r["val"] * 100 < usual and usual / 50 < r["val"] * scale < usual * 50:
                slips.append((r, r["val"], "scale"))
                r["val"] *= scale
                break
    return slips


def _sign(item: str, rows: list[dict], gaap: dict) -> list[tuple[dict, float, str]]:
    """Amounts tagged with the wrong sign, though the printed report was right; changes ``rows``.

    Another filing must show the opposite sign for the same period. Payments are then positive;
    tax can be either, so income before tax less net income, in the same filing, must agree.
    """
    slips = []

    def flip(r: dict) -> None:
        slips.append((r, r["val"], "sign"))
        r["val"] = -r["val"]

    told = {(r.get("start"), r["end"], r["val"]) for r in rows}
    doubtful = [r for r in rows if r["val"] and (r.get("start"), r["end"], -r["val"]) in told]
    if item == "tax":
        def given(tags: list[str]) -> dict[tuple, float]:
            return {(r["accn"], r.get("start"), r["end"]): r["val"] for tag in reversed(tags)
                    for r in gaap.get(tag, {}).get("units", {}).get("USD", [])}

        before, after = given(_BEFORE_TAX), given(["ProfitLoss", "NetIncomeLoss"])
        for r in doubtful:
            key = r["accn"], r.get("start"), r["end"]
            if key in before and key in after:
                tax = before[key] - after[key]
                if abs(tax + r["val"]) < 0.5 * abs(r["val"]):  # other items may lie between
                    flip(r)
    elif item in _PAYMENTS:
        for r in doubtful:
            if r["val"] < 0:
                flip(r)
    return slips


def _same_ends(gaap: dict) -> dict[str, str]:
    """Later filings sometimes give a quarter a date a few days off; map it to the first one."""
    first: dict[str, str] = {}
    for tag in FLOW_TAGS["net_income"]:
        for r in gaap.get(tag, {}).get("units", {}).get("USD", []):
            if r["form"] in _FORMS and "start" in r:
                first[r["end"]] = min(r["filed"], first.get(r["end"], "9999"))
    kept: list[str] = []
    same = {}
    for end in sorted(first, key=lambda e: (first[e], e)):
        near = [k for k in kept if abs(_days(k, end)) <= 10]
        if near:
            same[end] = near[0]
        else:
            kept.append(end)
    return same


def save_company(con: sqlite3.Connection, ticker: str, cik: int, company: dict) -> int:
    """Replace one company's figures by those in SEC's file; returns the number of quarters."""
    gaap = company["facts"].get("us-gaap")
    if not gaap:
        raise ValueError(f"{ticker}: files no US-GAAP figures")
    same = _same_ends(gaap)
    with con:
        for table in ("reported", "quarters", "corrections"):
            con.execute(f"DELETE FROM {table} WHERE ticker = ?", (ticker,))
        con.execute("INSERT OR REPLACE INTO companies VALUES (?, ?, ?)",
                    (ticker, cik, company.get("entityName", ticker)))
        for tags, dated in ((FLOW_TAGS, True), (SHARE_TAGS, True), (BALANCE_TAGS, False)):
            unit = "shares" if tags is SHARE_TAGS else "USD"
            for item, names in tags.items():
                tagged = []
                for tag in names:
                    rows = [dict(r) for r in gaap.get(tag, {}).get("units", {}).get(unit, [])
                            if r["form"] in _FORMS and ("start" in r) == dated]
                    con.executemany(
                        "INSERT INTO corrections VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        [(ticker, item, tag, r.get("start"), r["end"], r["accn"], was, r["val"],
                          why) for r, was, why in (
                             _scale(rows) if tags is SHARE_TAGS else _sign(item, rows, gaap))])
                    con.executemany(
                        "INSERT INTO reported VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        [(ticker, item, tag, r.get("start"), r["end"], r["val"], r["form"],
                          r["filed"], r["accn"]) for r in rows])
                    tagged.append((tag, [(r["filed"], r.get("start"),
                                          same.get(r["end"], r["end"]), r["val"], r["accn"],
                                          r["form"].startswith("10-K"))
                                         for r in rows]))
                con.executemany(
                    "INSERT INTO quarters VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    [(ticker, item, *v) for v in versions(
                        tagged, tags is FLOW_TAGS, item in _ANY_NAME)])
    return con.execute("SELECT count(DISTINCT end) FROM quarters WHERE ticker = ? AND item = "
                       "'net_income'", (ticker,)).fetchone()[0]


def save_prices(con: sqlite3.Connection, ticker: str, closes: list, splits: list) -> None:
    with con:
        for table, rows in (("prices", closes), ("splits", splits)):
            con.execute(f"DELETE FROM {table} WHERE ticker = ?", (ticker,))
            con.executemany(f"INSERT INTO {table} VALUES (?, ?, ?)",
                            [(ticker, *row) for row in rows])


def as_known(con: sqlite3.Connection, ticker: str, as_of: str) -> dict[str, dict[str, float]]:
    """For each item, value by quarter end as an investor could read it on ``as_of``."""
    found: dict[str, dict[str, float]] = defaultdict(dict)
    for item, end, value in con.execute(
            "SELECT item, end, value FROM quarters WHERE ticker = ? AND known_on <= ? "
            "ORDER BY known_on", (ticker, as_of)):
        found[item][end] = value
    return dict(found)
