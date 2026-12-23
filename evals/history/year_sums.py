"""List every year whose four quarters in the database differ from the reported year by 0.5%.

python evals/history/year_sums.py
"""

import sqlite3
from datetime import date

ITEMS = ("revenue", "cost", "gross_profit", "operating_income", "net_income", "tax", "interest",
         "operating_cash", "capex")


def apart(start: str, end: str) -> int:
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def main() -> None:
    con = sqlite3.connect("data/history.sqlite")
    checked = different = 0
    for (ticker,) in con.execute("SELECT ticker FROM companies ORDER BY ticker").fetchall():
        for item in ITEMS:
            key = (ticker, item)
            quarters = dict(con.execute("SELECT end, value FROM quarters WHERE ticker = ? AND "
                                        "item = ? ORDER BY known_on", key))
            years: dict[str, dict[str, float]] = {}
            for start, end, value, tag in con.execute(
                    "SELECT start, end, value, tag FROM reported WHERE ticker = ? AND item = ? "
                    "ORDER BY filed", key):
                if 350 <= apart(start, end) <= 380:
                    years.setdefault(end, {})[tag] = value
            ends = sorted(quarters)
            for end, by_tag in sorted(years.items()):
                last = [e for e in ends if e <= end][-4:]
                if len(last) < 4 or last[-1] != end or apart(last[0], end) > 300:
                    continue
                checked += 1
                total = sum(quarters[e] for e in last)
                # A company may report a year under two names, such as sales with and without fees.
                year = min(by_tag.values(), key=lambda v: abs(v - total))
                if abs(total - year) > 0.005 * abs(year):
                    different += 1
                    print(f"{ticker} {item} {end}: quarters {total / 1e6:,.0f}, "
                          f"year {year / 1e6:,.0f}")
    print(f"{checked} years checked, {different} differ")


if __name__ == "__main__":
    main()
