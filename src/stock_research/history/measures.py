"""Growth, margins and price multiples by quarter, as known on a given day."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta

from .store import as_known

# Figures first seen as last year's comparison were public long before; their day is unknown.
_PROMPT = 150


@dataclass(frozen=True)
class Quarter:
    """Money in USD millions, ratios in %; None where the company did not report enough."""

    end: str
    known_on: str  # when its net income was first filed
    revenue: float | None
    growth: float | None  # against the same quarter a year earlier
    gross_margin: float | None
    operating_margin: float | None
    net_income: float | None
    year_net_income: float | None  # the last four quarters
    year_core: float | None  # operating income less interest, after tax
    year_free_cash: float | None
    price: float | None  # first close after known_on
    earnings_multiple: float | None  # market value to year_net_income
    core_multiple: float | None  # market value to year_core
    price_after_year: float | None  # % change in the next 12 months, splits taken out


def _apart(a: str, b: str) -> int:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def _split(con: sqlite3.Connection, ticker: str, after: str, until: str) -> float:
    parts = 1.0
    for (ratio,) in con.execute("SELECT ratio FROM splits WHERE ticker = ? AND day > ? AND day <= ?",
                                (ticker, after, until)):
        parts *= ratio
    return parts


def _close(con: sqlite3.Connection, ticker: str, after: str, as_of: str) -> tuple | None:
    """The first close after a day: filings often arrive when the market has shut."""
    found = con.execute("SELECT day, close FROM prices WHERE ticker = ? AND day > ? AND day <= ? "
                        "ORDER BY day LIMIT 1", (ticker, after, as_of)).fetchone()
    return found if found and _apart(after, found[0]) <= 7 else None


def shares(con: sqlite3.Connection, ticker: str, day: str) -> float | None:
    """Diluted shares as last filed by ``day``, restated for splits since that filing."""
    found = con.execute(
        "SELECT value, filed FROM reported WHERE ticker = ? AND item = 'diluted_shares' "
        "AND filed <= ? ORDER BY end DESC, filed DESC, start DESC LIMIT 1",
        (ticker, day)).fetchone()
    return found[0] * _split(con, ticker, found[1], day) if found else None


def measures(con: sqlite3.Connection, ticker: str, as_of: str) -> list[Quarter]:
    known = as_known(con, ticker, as_of)
    if not known.get("net_income"):
        raise LookupError(f"{ticker} is not in the database, or had filed nothing by {as_of}")
    first = dict(con.execute(
        "SELECT end, min(known_on) FROM quarters WHERE ticker = ? AND item = 'net_income' "
        "GROUP BY end", (ticker,)))
    ends = sorted(known["net_income"])

    def at(item: str, end: str) -> float | None:
        value = known.get(item, {}).get(end)
        return None if value is None else value / 1e6

    def year(item: str, n: int) -> float | None:
        """The four quarters up to ``ends[n]``, if all are known and follow each other."""
        last = ends[max(n - 3, 0):n + 1]
        values = [at(item, e) for e in last]
        if len(last) < 4 or None in values or _apart(last[0], last[3]) > 300:
            return None
        return sum(values)

    def share(part: float | None, whole: float | None) -> float | None:
        return 100 * part / whole if part is not None and whole and whole > 0 else None

    made = []
    for n, end in enumerate(ends):
        revenue = at("revenue", end)
        before = [e for e in ends[:n] if 354 <= _apart(e, end) <= 374]
        old = at("revenue", before[-1]) if before else None
        gross = at("gross_profit", end)
        if gross is None and revenue is not None and at("cost", end) is not None:
            gross = revenue - at("cost", end)

        earned, operating, tax = (year(i, n) for i in ("net_income", "operating_income", "tax"))
        core = None
        interest = year("interest", n)
        if interest is None and not any(at("interest", e) for e in ends[max(n - 3, 0):n + 1]):
            interest = 0  # a company that reports none is taken to pay none of note
        if None not in (earned, operating, tax, interest):
            rate = min(max(tax / (earned + tax), 0), 0.35) if earned + tax > 0 else 0.0
            core = (operating - interest) * (1 - rate)
        cash, spent = year("operating_cash", n), year("capex", n)

        told = first[end]
        paid = _close(con, ticker, told, as_of) if _apart(end, told) <= _PROMPT else None
        count = shares(con, ticker, told)
        market = None
        if paid and count:
            market = paid[1] * count * _split(con, ticker, told, paid[0]) / 1e6
        change = None
        if paid:
            target = str(date.fromisoformat(paid[0]) + timedelta(days=365))
            later = _close(con, ticker, target, as_of)
            if later:
                change = 100 * (later[1] * _split(con, ticker, paid[0], later[0]) / paid[1] - 1)

        def multiple(earnings: float | None, market: float | None = market) -> float | None:
            return market / earnings if market and earnings and earnings > 0 else None

        made.append(Quarter(
            end, told, revenue, 100 * (revenue / old - 1) if revenue is not None and old else None,
            share(gross, revenue), share(at("operating_income", end), revenue),
            at("net_income", end), earned, core,
            cash - spent if None not in (cash, spent) else None,
            paid[1] if paid else None, multiple(earned), multiple(core), change))
    return made


def markdown(ticker: str, as_of: str, rows: list[Quarter]) -> str:
    def cell(value: float | None, form: str) -> str:
        return "－" if value is None else format(value, form)

    lines = [f"# {ticker}：逐季財報與股價", "",
             (f"分析日期 {as_of}，由程式依 SEC 申報資料計算，未使用模型，亦非投資建議。"
              "金額單位為億美元；「－」表示公司未申報足夠的數字。"), "",
             ("| 季末 | 公布日 | 營收 | 年增率 | 毛利率 | 營業利益率 | 淨利 | 近四季自由現金流 "
              "| 公布後股價 | 本益比 | 本業本益比 | 之後一年股價 |"),
             "| --- |" + " --- |" * 11]
    for q in reversed(rows):
        cells = [q.end, q.known_on,
                 cell(q.revenue and q.revenue / 100, ",.1f"), cell(q.growth, "+.0f"),
                 cell(q.gross_margin, ".1f"), cell(q.operating_margin, ".1f"),
                 cell(q.net_income and q.net_income / 100, ",.1f"),
                 cell(q.year_free_cash and q.year_free_cash / 100, ",.1f"),
                 cell(q.price, ",.2f"), cell(q.earnings_multiple, ".1f"),
                 cell(q.core_multiple, ".1f"), cell(q.price_after_year, "+.0f")]
        lines.append("| " + " | ".join(cells) + " |")
    lines += ["", ("年增率、利潤率與「之後一年股價」的單位為 %。股價為當日實際價格，"
                   "未還原股票分割；「之後一年股價」已排除分割影響，但不含股利。"
                   "公布日晚於季末 150 天以上者，為其後財報才附上的去年同期數字，故不列股價。"
                   "淨利包含投資損益，本業本益比則不包含。"), ""]
    return "\n".join(lines)
