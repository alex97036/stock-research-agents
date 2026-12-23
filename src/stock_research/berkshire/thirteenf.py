"""Berkshire Hathaway's quarterly 13F holdings, read from SEC's XML information tables."""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path


def _strip(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def read_table(xml: bytes) -> list[dict]:
    """One row per line of the table: issuer, class, CUSIP, value in USD, shares."""
    rows = []
    for node in ET.fromstring(xml):
        cells = {_strip(c.tag): c for c in node.iter()}
        rows.append({"issuer": cells["nameOfIssuer"].text.strip(),
                     "class": cells["titleOfClass"].text.strip(),
                     "cusip": cells["cusip"].text.strip().upper(),
                     "value": float(cells["value"].text),
                     "shares": float(cells["sshPrnamt"].text)})
    return rows


def holdings(folder: Path) -> dict[str, dict[str, dict]]:
    """Shares and value by quarter end and CUSIP, amendments included.

    An amendment either adds holdings that were kept confidential or restates the whole table.

    SEC asked for values in thousands of dollars until the end of 2022, in dollars after.
    """
    listed = json.loads((folder / "13f-list.json").read_text())
    kinds = json.loads((folder / "amendments.json").read_text())
    made: dict[str, dict[str, dict]] = defaultdict(dict)
    for form, filed, accession, period in sorted(listed, key=lambda row: row[1]):
        path = folder / "13f" / f"{accession}.xml"
        if not path.exists():
            continue
        if kinds.get(accession) == "RESTATEMENT":  # it replaces what was filed before
            made[period] = {}
        scale = 1000.0 if filed < "2023-01-01" else 1.0
        for row in read_table(path.read_bytes()):
            if row["class"].upper().startswith(("PUT", "CALL")) or "NOTE" in row["class"].upper():
                continue
            have = made[period].setdefault(row["cusip"], {
                "issuer": row["issuer"], "class": row["class"], "shares": 0.0, "value": 0.0})
            have["shares"] += row["shares"]
            have["value"] += row["value"] * scale
    return dict(made)


def issuer_key(name: str) -> str:
    """A loose form of a company name, to match it with SEC's list of tickers."""
    name = re.sub(r"[^A-Z0-9 ]", " ", name.upper())
    name = re.sub(r"\b(INC|CORP|CORPORATION|CO|COMPANY|LTD|PLC|THE|NEW|DEL|HLDGS|HOLDINGS|"
                  r"GROUP|CL A|CL B|COM)\b", " ", name)
    return " ".join(name.split())


def positions(made: dict[str, dict[str, dict]], names: dict[str, list]) -> dict[str, dict[str, dict]]:
    """Shares and value by ticker and quarter end, for the companies ``names`` maps.

    A CUSIP takes the ticker of any name it was ever listed under, as issuers are renamed.
    """
    ticker_of: dict[str, str] = {}
    for period in made.values():
        for cusip, row in period.items():
            if row["issuer"] in names:
                ticker_of[cusip] = names[row["issuer"]][0]
    found: dict[str, dict[str, dict]] = defaultdict(dict)
    for end, period in sorted(made.items()):
        for cusip, row in period.items():
            if cusip in ticker_of:
                have = found[ticker_of[cusip]].setdefault(end, {"shares": 0.0, "value": 0.0})
                have["shares"] += row["shares"]
                have["value"] += row["value"]
    return dict(found)
