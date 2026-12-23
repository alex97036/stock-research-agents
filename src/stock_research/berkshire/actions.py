"""Berkshire's large purchases and sales, and what the filings showed when each was decided.

The rules are those of docs/berkshire-actions.md, written before the figures were looked at.
"""

from __future__ import annotations

import sqlite3
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from statistics import median

from ..history.measures import measures, shares
from ..history.store import as_known

BUY, SELL = 0.25, -0.25  # change in shares, splits taken out
STILL = 0.10


@dataclass
class Event:
    ticker: str
    kind: str  # "buy", "sell" or "hold"
    end: str  # quarter end of the decision
    start: str  # the quarter before it ended here; what was public then counts
    change: float | None  # in shares, against the quarter before; None for a first purchase
    value: float  # USD at the quarter end, or before a sale that emptied the position
    quarters: int = 1  # same-direction quarters merged into this one
    special: str = ""


def _split_basis(con: sqlite3.Connection, ticker: str, day: str) -> float:
    parts = 1.0
    for (ratio,) in con.execute("SELECT ratio FROM splits WHERE ticker = ? AND day > ?",
                                (ticker, day)):
        parts *= ratio
    return parts


def events(held: dict[str, dict[str, dict]], ends: list[str], con: sqlite3.Connection,
           special: dict[str, dict[str, str]]) -> list[Event]:
    """Purchases and sales as the rules define them, and the quarters with no action."""
    made: list[Event] = []
    for ticker, by_end in held.items():
        size = [by_end.get(e, {}).get("shares", 0.0) * _split_basis(con, ticker, e) for e in ends]
        value = [by_end.get(e, {}).get("value", 0.0) for e in ends]
        last_kind = None
        for n in range(1, len(ends)):
            before, now = size[n - 1], size[n]
            if before == 0 and now == 0:
                last_kind = None
                continue
            change = None if before == 0 else now / before - 1
            kind = ("buy" if change is None or change >= BUY else
                    "sell" if change <= SELL else "hold" if abs(change) < STILL else "other")
            if kind in ("buy", "sell") and kind == last_kind:
                made[-1].quarters += 1
                continue
            last_kind = kind if kind in ("buy", "sell") else None
            if kind == "other" or (kind == "hold" and before == 0):
                continue
            note = special.get(ticker, {}).get(ends[n], "")
            made.append(Event(ticker, kind, ends[n], ends[n - 1], change,
                              value[n] if now else value[n - 1], special=note))
    return made


@dataclass
class Seen:
    """What the filings and prices showed at the start of the decision quarter."""

    price: float | None  # average close during the quarter
    multiple: float | None  # market value at that price over core earnings, or net income
    multiple_kind: str  # "core" or "net"
    own_median: float | None  # the same multiple when each report of ten years came out
    below_high: float | None  # % below the highest close of the year before the quarter
    year_change: float | None  # % change of the price in the year before the quarter
    margin_now: float | None  # operating margin, last four quarters
    margin_before: float | None  # the twelve quarters before those
    growth: float | None  # revenue of the last four quarters against the four before
    free_cash: float | None  # last four quarters, USD millions
    roe: float | None  # net income of twelve quarters over average equity, a year's worth


def _closes(con: sqlite3.Connection, ticker: str, after: str, until: str) -> list[float]:
    return [c for (c,) in con.execute("SELECT close FROM prices WHERE ticker = ? AND day > ? "
                                      "AND day <= ? ORDER BY day", (ticker, after, until))]


def seen(con: sqlite3.Connection, e: Event) -> Seen | None:
    try:
        rows = measures(con, e.ticker, e.start)
    except LookupError:
        return None
    during = _closes(con, e.ticker, e.start, e.end)
    price = sum(during) / len(during) if during else None
    year_ago = str(date.fromisoformat(e.start) - timedelta(days=365))
    year = _closes(con, e.ticker, year_ago, e.start)
    last = rows[-1]
    count = shares(con, e.ticker, e.start)
    kind, earned = ("core", last.year_core) if last.year_core else ("net", last.year_net_income)
    multiple = (price * count / 1e6 / earned if price and count and earned and earned > 0
                else None)
    past = [q.core_multiple if kind == "core" else q.earnings_multiple for q in rows
            if (date.fromisoformat(e.start) - date.fromisoformat(q.end)).days <= 3653]
    past = [m for m in past if m is not None]

    def margin(quarters: list) -> float | None:
        pairs = [(q.operating_margin, q.revenue) for q in quarters]
        if not quarters or any(m is None or r is None for m, r in pairs):
            return None
        return sum(m * r for m, r in pairs) / sum(r for _, r in pairs)

    def revenue(quarters: list) -> float | None:
        values = [q.revenue for q in quarters]
        return sum(values) if len(values) == 4 and None not in values else None

    now, before = revenue(rows[-4:]), revenue(rows[-8:-4])
    known = as_known(con, e.ticker, e.start)
    equity = [known.get("equity", {}).get(q.end) for q in rows[-13:]]
    earned12 = [q.net_income for q in rows[-12:]]
    roe = None
    if len(rows) >= 13 and None not in equity and None not in earned12:
        average = sum(equity) / len(equity) / 1e6
        roe = 100 * sum(earned12) / 3 / average if average > 0 else None
    return Seen(
        price, multiple, kind, median(past) if past else None,
        100 * (1 - year[-1] / max(year)) if year else None,
        100 * (year[-1] / year[0] - 1) if len(year) > 200 else None,
        margin(rows[-4:]), margin(rows[-16:-4]) if len(rows) >= 16 else None,
        100 * (now / before - 1) if now and before else None, last.year_free_cash, roe)


def tests(s: Seen) -> dict[str, bool | None]:
    """Each hypothesis for one event: True, False, or None where a figure is missing."""
    def known(*values: float | None) -> bool:
        return None not in values

    worse = None
    if known(s.margin_now, s.margin_before) or s.growth is not None:
        worse = bool((known(s.margin_now, s.margin_before)
                      and s.margin_now < s.margin_before - 2) or (s.growth is not None
                                                                  and s.growth < 0))
    return {
        "B1": s.multiple < s.own_median if known(s.multiple, s.own_median) else None,
        "B2": s.below_high >= 20 if known(s.below_high) else None,
        "B3": (s.margin_now >= s.margin_before - 2
               if known(s.margin_now, s.margin_before) else None),
        "B4": s.free_cash > 0 if known(s.free_cash) else None,
        "B5": s.roe >= 15 if known(s.roe) else None,
        "S1": worse,
        "S2": s.multiple > s.own_median if known(s.multiple, s.own_median) else None,
        "S3": s.year_change >= 20 if known(s.year_change) else None,
    }


def record(con: sqlite3.Connection, e: Event) -> dict:
    found = seen(con, e)
    return {**asdict(e), "seen": asdict(found) if found else None,
            "tests": tests(found) if found else {}}


BUFFETT_UNTIL = "2025-12-31"  # Greg Abel became chief executive on 1 January 2026


def summary(records: list[dict]) -> dict[str, dict[str, tuple[int, int]]]:
    """For each hypothesis and group, how often it held among the events it could be tested on."""
    groups: dict[str, list[dict]] = {}
    for r in records:
        if r["special"] or r["end"] > BUFFETT_UNTIL:
            continue
        early = r["end"] <= "2019-12-31"
        for name in (r["kind"], f"{r['kind']} {'2013-2019' if early else '2020-2025'}"):
            groups.setdefault(name, []).append(r)
    made: dict[str, dict[str, tuple[int, int]]] = {}
    for name, rows in groups.items():
        for test in ("B1", "B2", "B3", "B4", "B5", "S1", "S2", "S3"):
            values = [r["tests"].get(test) for r in rows]
            known = [v for v in values if v is not None]
            made.setdefault(test, {})[name] = (sum(known), len(known))
    return made
