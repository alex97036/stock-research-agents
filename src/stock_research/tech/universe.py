"""Each year's largest US tech companies, delisted ones included, from SEC data alone.

Size is the public float that each company states on the cover of its 10-K: the market value
of shares held by non-affiliates on the last day of its second fiscal quarter. It is a market
value of that day, so it needs no price history, and SEC keeps it for companies long gone.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

from ..rag.edgar import _get

# Standard Industrial Classification codes counted as tech: computers, communications
# equipment, electronic components and semiconductors, semiconductor equipment and test
# instruments, and computer services and software.
TECH_SIC = (set(range(3570, 3580)) | set(range(3661, 3670)) | set(range(3670, 3680))
            | {3559, 3825, 3827} | set(range(7370, 7380)))
_MAX_FLOAT = 3e12  # above any US company in 2010-2021; a larger value is a tagging error
# A float more than 100 times total assets is a scale error in the filing (a value given in
# thousands tagged as dollars, say). Among companies that pass, the real ratios reach about 15
# (Datadog, Palantir); the next, 63 for SailPoint in 2018, is such an error.
_MAX_TIMES_ASSETS = 30
_BROWSE = ("https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&SIC={sic}"
           "&owner=include&count=100&start={start}&output=atom")


def _cached(path: Path, url: str) -> bytes:
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(_get(url))
        time.sleep(0.15)
    return path.read_bytes()


def companies_by_sic(folder: Path) -> dict[int, tuple[str, int]]:
    """CIK -> (name, SIC) for every company SEC lists under a tech code, active or not."""
    found: dict[int, tuple[str, int]] = {}
    for sic in sorted(TECH_SIC):
        start = 0
        while True:
            page = _cached(folder / "sic" / f"{sic}-{start}.xml", _BROWSE.format(sic=sic, start=start))
            text = page.decode("latin-1")
            entries = text.split("<entry>")[1:]
            for entry in entries:
                cik = re.search(r"<cik>(\d+)</cik>", entry)
                name = re.search(r"<title>(.*?)</title>", entry, re.DOTALL)
                if cik and name:
                    found[int(cik.group(1))] = (re.sub(r"\s+", " ", name.group(1)).strip(), sic)
            if len(entries) < 100:
                break
            start += 100
    return found


# A value counts for ``year`` if dated in the 18 months to the first week of July: fiscal
# quarters end up to a week after 30 June (Intel's on 1 July), and a company whose fiscal
# year moved, such as Qualcomm in 2019, may have no float dated in the twelve months before.
def _window(year: int) -> tuple[str, str]:
    return f"{year - 2}-12-31", f"{year}-07-07"


def _quarters(year: int) -> list[str]:
    """SEC's quarterly frames that can hold a value dated in ``_window(year)``; a frame takes
    values up to about six weeks from its quarter's end."""
    return [f"CY{year - 2}Q4I"] + [f"CY{year - 1}Q{q}I" for q in range(1, 5)] + [
        f"CY{year}Q1I", f"CY{year}Q2I", f"CY{year}Q3I"]


def _frame(folder: Path, kind: str, quarter: str) -> list[dict]:
    tag = {"float": "dei/EntityPublicFloat", "assets": "us-gaap/Assets"}[kind]
    url = f"https://data.sec.gov/api/xbrl/frames/{tag}/USD/{quarter}.json"
    return json.loads(_cached(folder / kind / f"{quarter}.json", url))["data"]


def _latest(folder: Path, kind: str, year: int) -> dict[int, dict]:
    latest: dict[int, dict] = {}
    for quarter in _quarters(year):
        for row in _frame(folder, kind, quarter):
            start, end = _window(year)
            if row["val"] > 0 and start < row["end"] <= end and (
                    row["cik"] not in latest or row["end"] > latest[row["cik"]]["end"]):
                latest[row["cik"]] = row
    return latest


def _plausible(value: float, assets: float) -> bool:
    return value < _MAX_FLOAT and value <= _MAX_TIMES_ASSETS * assets


def floats(folder: Path, year: int) -> dict[int, dict]:
    """CIK -> the latest public float in ``_window(year)``. A value that cannot be right is
    divided by a thousand, up to three times, until it can (Qualcomm's 2011 float was filed a
    million times too large); a value still wrong after that is left out."""
    assets = _latest(folder, "assets", year)
    kept = {}
    for cik, row in _latest(folder, "float", year).items():
        # Still reporting: a balance sheet dated after mid-December keeps an older float from
        # bringing back a company that had been bought or reorganised (Avago in 2016).
        if cik not in assets or assets[cik]["end"] <= f"{year - 1}-12-15":
            continue
        for times in range(4):
            if _plausible(row["val"] / 1000 ** times, assets[cik]["val"]):
                kept[cik] = {**row, "val": row["val"] / 1000 ** times, "scaled": 1000 ** times}
                break
    return kept


def largest(year: int, tech: dict[int, tuple[str, int]], folder: Path, size: int = 30) -> list[dict]:
    rows = [{"cik": cik, "name": tech[cik][0], "sic": tech[cik][1], "float": r["val"],
             "dated": r["end"], "scaled": r["scaled"]}
            for cik, r in floats(folder, year).items() if cik in tech]
    return sorted(rows, key=lambda r: -r["float"])[:size]
