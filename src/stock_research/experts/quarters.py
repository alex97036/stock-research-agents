"""Quarterly trends and peers' latest quarters, from the history database, for the experts.

Every figure is worked out by program and cited by its reference; see docs/history-database.md.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path
from statistics import median

from ..history.measures import Quarter, measures
from .facts import Fact, FactSheet, fiscal_year

_SOURCE = "history database (SEC filings and daily prices)"
_YEARS, _RECENT = 6, 4
_SERIES = (("growth", "Revenue growth against the same quarter a year earlier", "%"),
           ("gross_margin", "Gross margin", "%"),
           ("operating_margin", "Operating margin", "%"),
           ("core_multiple", ("Market value when the report came out, divided by core earnings of "
            "the last four quarters"), "times"))


def _apart(a: str, b: str) -> int:
    return abs((date.fromisoformat(b) - date.fromisoformat(a)).days)


def same_quarter(rows: list[Quarter], years: int = _YEARS) -> list[Quarter]:
    """The latest quarter and those ending about a whole number of years before it."""
    last = rows[-1]
    found = [q for q in rows if any(abs(_apart(q.end, last.end) - 365.25 * k) <= 14
                                    for k in range(years))]
    return found[-years:]


def figures(con: sqlite3.Connection, sheet: FactSheet, peers: list[str]) -> list[str]:
    """Add S and K figures to ``sheet``; returns what could not be worked out."""
    gaps: list[str] = []
    try:
        rows = measures(con, sheet.ticker, sheet.as_of)
    except LookupError:
        return [f"{sheet.ticker} 不在歷史資料庫中，未提供逐季趨勢"]
    last = rows[-1]

    def add(id: str, label: str, unit: str, values: dict[int, float | None]) -> None:
        kept = {y: v for y, v in values.items() if v is not None}
        if kept:
            sheet.facts[id] = Fact(id, label, unit, kept, _SOURCE)

    for n, (key, label, unit) in enumerate(_SERIES, 1):
        add(f"S{n}", f"{label}, for the quarter ending in the same month each year (latest "
            f"ended {last.end}); keyed by the year the quarter ended", unit,
            {fiscal_year(q.end): getattr(q, key) for q in same_quarter(rows)})
    n = len(_SERIES) + 1
    for q in rows[-_RECENT:]:
        for key, label, unit in _SERIES[:3]:
            add(f"S{n}", f"{label}, quarter ended {q.end}", unit,
                {fiscal_year(q.end): getattr(q, key)})
            n += 1
    ten = [q.core_multiple for q in rows
           if q.core_multiple is not None and _apart(q.end, last.end) <= 3653]
    year = fiscal_year(last.end)
    for id, name, pick in (("S17", "middle", median), ("S18", "lowest", min),
                           ("S19", "highest", max)):
        add(id, f"Core earnings multiple when each report came out, {name} figure over the "
            f"{len(ten)} quarters of the ten years to {last.end}", "times",
            {year: pick(ten) if ten else None})

    latest: dict[str, Quarter] = {}
    for peer in peers:
        try:
            latest[peer] = measures(con, peer, sheet.as_of)[-1]
        except LookupError:
            gaps.append(f"同業 {peer} 不在歷史資料庫中")
    n = 1
    for key, label, unit in _SERIES:
        for peer, q in latest.items():
            add(f"K{n}", f"{peer}: {label}, quarter ended {q.end}", unit, {year: getattr(q, key)})
            n += 1
        values = [getattr(q, key) for q in latest.values() if getattr(q, key) is not None]
        add(f"K{n}", f"{label}, middle figure of the peers' latest quarters "
            f"({', '.join(latest)})", unit, {year: median(values) if values else None})
        n += 1
    return gaps


def for_model(sheet: FactSheet) -> str:
    if not any(id[0] in "SK" for id in sheet.facts):
        return ""
    return ("Quarterly figures from the history database: S figures are the company's own "
            "quarters (S1-S4 the same quarter in past years, then the latest four quarters, then "
            "its past price multiples); K figures are the peers' latest quarters. A figure is "
            "keyed by the calendar year its quarter ended; cite it like any other.")


def markdown(sheet: FactSheet, gaps: list[str]) -> list[str]:
    """A table of the figures given to the experts."""
    def cell(fact: Fact) -> str:
        return " ／ ".join(f"{y}：{fact.show(y)}" for y in sorted(fact.values))

    shown = [f for id, f in sheet.facts.items() if id[0] in "SK"]
    if not shown and not gaps:
        return []
    lines = ["## 逐季趨勢與同業最新一季", "",
             ("由程式自歷史資料庫計算，只採用分析日前已公布的財報；本業本益比為財報公布後首個收盤價"
             "計算的市值除以近四季本業獲利。"), "", "| 代號 | 項目 | 數值 |", "| --- | --- | --- |"]
    lines += [f"| {f.id} | {f.label} | {cell(f)} |" for f in shown]
    lines += [""] + [f"- {g}" for g in gaps] + ([""] if gaps else [])
    return lines


def add(sheet: FactSheet, peers: list[str], db: Path) -> list[str]:
    if not db.exists():
        return ["歷史資料庫不存在，未提供逐季趨勢"]
    con = sqlite3.connect(db)
    try:
        return figures(con, sheet, peers)
    finally:
        con.close()
