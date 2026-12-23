"""What today's price asks of a company, and what simple scenarios say it is worth.

The rules and assumptions are written down in docs/valuation-and-comparison.md.
"""

from __future__ import annotations

from dataclasses import dataclass

YEARS = 10
LATER_GROWTH = 0.03
RETURNS = (0.10, 0.15)
STEP = 0.05
CAP = 0.10
INFLATION = 0.025
SOURCE = "Credit Suisse, The Base Rate Book (2016), exhibit 4, years 1950-2015"

# Share of companies, in %, by yearly growth of net income over ten years after inflation. The
# first figure is for growth of -50% to -40%; each next one is ten points higher.
_RATES = (
    (50_000, "年營收逾 500 億美元的公司",
     (0, .2, 1.9, 6.2, 27.6, 41.7, 14.1, 6.1, 1.9, .2, .1)),
    (25_000, "年營收逾 250 億美元的公司",
     (0, .2, 1.6, 6.7, 24.0, 41.8, 18.3, 5.3, 1.7, .2, .1)),
    (12_000, "年營收 120 億至 250 億美元的公司",
     (.1, .6, 1.5, 5.7, 22.4, 43.3, 19.2, 4.5, 1.6, .5, .2, .1, .1, .1)),
    (0, "各種規模的公司", (.1, .3, 1.0, 4.2, 18.7, 47.8, 20.5, 5.1, 1.5, .6, .2, .1)),
)


def worth(earnings: float, growth: float, rate: float) -> float:
    """Present value of earnings that grow for ten years and then at the later rate."""
    total = 0.0
    for year in range(1, YEARS + 1):
        earnings *= 1 + growth
        total += earnings / (1 + rate) ** year
    return total + earnings * (1 + LATER_GROWTH) / (rate - LATER_GROWTH) / (1 + rate) ** YEARS


def growth_needed(price: float, earnings: float, rate: float) -> float | None:
    """Yearly growth over ten years at which ``price`` returns ``rate``."""
    if earnings <= 0:
        return None
    low, high = -0.9, 5.0
    for _ in range(100):
        middle = (low + high) / 2
        low, high = (middle, high) if worth(earnings, middle, rate) < price else (low, middle)
    return low


def how_often(growth: float, revenue: float) -> tuple[float, str]:
    """Share of past companies of this size, in %, that grew at least this fast."""
    label, shares = next((name, s) for floor, name, s in _RATES if revenue >= floor)
    real = 100 * ((1 + growth) / (1 + INFLATION) - 1)
    reached = 0.0
    for n, share in enumerate(shares):
        start = -50 + 10 * n
        reached += share * min(1.0, max(0.0, (start + 10 - real) / 10))
    return 100 * reached / sum(shares), label


@dataclass(frozen=True)
class Scenario:
    name: str
    growth: float
    values: dict[float, tuple[float, float]]  # by yearly return: market value, low and high


@dataclass(frozen=True)
class Valuation:
    market: float
    earnings: tuple[float, float]  # owner earnings, low and high
    scenarios: tuple[Scenario, ...]
    needed: dict[float, tuple[float, float]]  # growth needed from the high and the low start
    odds: dict[float, tuple[float, float]]  # how often that happened, in the same order
    reference: str

    def verdict(self) -> str:
        _, base, best = self.scenarios
        if self.market < base.values[RETURNS[0]][0]:
            return "met"
        return "not_met" if self.market > best.values[RETURNS[0]][1] else "mixed"


    def explain(self, price: float) -> str:
        """The verdict in words. A model once mistook a value per share for a growth rate."""
        _, base, best = self.scenarios
        rate = RETURNS[0]
        share = price / self.market
        (low, high), (_, top) = base.values[rate], best.values[rate]
        place = {"met": "低於基準情境的整個範圍", "not_met": "高於樂觀情境的上限",
                 "mixed": "介於基準情境的下限與樂觀情境的上限之間"}[self.verdict()]
        easy, hard = self.needed[rate]
        often, seldom = self.odds[rate]
        return (f"目前股價為 {price:,.2f} 美元，{place}。若要有每年 {rate:.0%} 的報酬，"
                f"基準情境（每年成長 {base.growth:.1%}）的每股價值為 {low * share:,.2f} 至 "
                f"{high * share:,.2f} 美元，樂觀情境（每年成長 {best.growth:.1%}）最高為 "
                f"{top * share:,.2f} 美元。以目前股價買進而要有此報酬，業主盈餘未來十年每年須成長 "
                f"{easy:.1%} 至 {hard:.1%}；歷史上{self.reference}有 {seldom:.1f}% 至 {often:.1f}% "
                "達成。結果取決於假設的成長率，並非確定價值。")


def value(market: float, earnings: tuple[float, float], revenue: dict[int, float],
          ) -> Valuation | None:
    """``revenue`` by year sets the base growth. No valuation if owner earnings are negative."""
    low, high = sorted(earnings)
    if low <= 0 or len(revenue) < 2:
        return None
    first, last = min(revenue), max(revenue)
    grown = (revenue[last] / revenue[first]) ** (1 / (last - first)) - 1
    base = min(max(grown, 0.0), CAP)
    scenarios = tuple(
        Scenario(name, g, {r: (worth(low, g, r), worth(high, g, r)) for r in RETURNS})
        for name, g in (("悲觀", base - STEP), ("基準", base), ("樂觀", base + STEP)))
    needed = {r: (growth_needed(market, high, r), growth_needed(market, low, r)) for r in RETURNS}
    odds = {r: tuple(how_often(g, revenue[last])[0] for g in pair) for r, pair in needed.items()}
    return Valuation(market, (low, high), scenarios, needed, odds, how_often(0, revenue[last])[1])
