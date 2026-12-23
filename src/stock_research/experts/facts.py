"""Figures the experts share: taken from SEC structured data and worked out by program."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .valuation import Valuation

# The first tag that reports a year is used, because companies name the same item differently.
_TAGS = {
    "revenue": ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax",
                "SalesRevenueNet"],
    "cost": ["CostOfRevenue", "CostOfGoodsAndServicesSold",
             "CostOfGoodsSold"],
    "operating_income": ["OperatingIncomeLoss"],
    # The later tags include minority interests; they count only for years the first one lacks.
    "net_income": ["NetIncomeLoss", "NetIncomeLossAvailableToCommonStockholdersBasic",
                   "ProfitLoss"],
    "operating_cash": ["NetCashProvidedByUsedInOperatingActivities"],
    "capex": ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"],
    "depreciation": ["DepreciationDepletionAndAmortization",
                     "DepreciationAmortizationAndAccretionNet", "DepreciationAndAmortization"],
    "plant_depreciation": ["Depreciation"],  # used with the next where no total is tagged
    "intangible_amortization": ["AmortizationOfIntangibleAssets"],
    "equity": ["StockholdersEquity",
               "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"],
    "cash": ["CashAndCashEquivalentsAtCarryingValue"],
    "long_term_debt": ["LongTermDebt",
                       "LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities"],
    "short_term_debt": ["ShortTermBorrowings", "CommercialPaper"],
    "finance_leases": ["FinanceLeaseLiability"],
    "buybacks": ["PaymentsForRepurchaseOfCommonStock"],
    "dividends": ["PaymentsOfDividendsCommonStock", "PaymentsOfDividends"],
    "diluted_shares": ["WeightedAverageNumberOfDilutedSharesOutstanding"],
}
_STALE = 460  # days: a year, and the time a company has to file
_AT_YEAR_END = {"equity", "cash", "long_term_debt", "short_term_debt", "finance_leases"}
_MILLIONS = [
    ("N1", "Revenue", "revenue"), ("N2", "Operating income", "operating_income"),
    ("N3", "Net income attributable to shareholders", "net_income"),
    ("N4", "Operating cash flow", "operating_cash"), ("N5", "Capital expenditure", "capex"),
    ("N6", "Depreciation and amortization", "depreciation"),
    ("N7", "Shareholders' equity", "equity"), ("N8", "Cash and cash equivalents", "cash"),
    ("N9", "Long-term debt including the current part, without operating leases", "long_term_debt"),
    ("N10", "Short-term borrowings", "short_term_debt"),
    ("N11", "Share repurchases", "buybacks"), ("N12", "Dividends paid", "dividends"),
    ("N13", "Diluted shares (average)", "diluted_shares"),
    ("N14", "Finance lease liabilities, which N9 and C8 may leave out", "finance_leases"),
]


@dataclass
class Fact:
    """One measure over fiscal years, keyed by the calendar year in which each year ended."""

    id: str
    label: str
    unit: str  # "USD millions", "millions", "%", "times" or "USD"
    values: dict[int, float]
    source: str = "SEC XBRL company facts"
    formula: str = ""

    def show(self, year: int) -> str:
        value = self.values[year]
        if self.unit == "%":
            return f"{value:.1f}%"
        if self.unit == "times":
            return f"{value:.1f} 倍"
        if self.unit == "USD":
            return f"{value:,.2f} 美元"
        if self.unit == "millions":
            return f"{value / 100:,.1f} 億股"
        return f"{value / 100:,.1f} 億美元"


@dataclass
class FactSheet:
    ticker: str
    as_of: str
    year_ends: dict[int, str]
    facts: dict[str, Fact] = field(default_factory=dict)
    revenue: dict[int, float] = field(default_factory=dict)  # with one earlier year

    def missing(self) -> list[str]:
        """Figures absent for the latest year, usually because the company changed its tags."""
        latest = max(self.year_ends)
        have = {id for id, fact in self.facts.items() if latest in fact.values}
        return [f"{id} {label}" for id, label, _ in _MILLIONS if id not in have]

    def for_model(self) -> str:
        lines = ["Fiscal years: " + "; ".join(f"{y} = year ended {e}"
                                              for y, e in sorted(self.year_ends.items()))]
        for fact in self.facts.values():
            values = "; ".join(f"{y}: {v:,.2f}" for y, v in sorted(fact.values.items()))
            formula = f" [= {fact.formula}]" if fact.formula else ""
            lines.append(f"{fact.id} {fact.label} ({fact.unit}){formula}: {values}")
        if self.missing():
            lines.append(f"No figure was found for {max(self.year_ends)}: "
                         + "; ".join(self.missing()))
        return "\n".join(lines)


def add_context(sheet: FactSheet, peers: list[FactSheet], valuation: Valuation | None) -> None:
    """Make the comparisons and the valuation citable, as figures of the latest year."""
    year = max(sheet.year_ends)

    def add(id: str, label: str, unit: str, value: float | None, formula: str) -> None:
        if value is not None:
            sheet.facts[id] = Fact(id, label, unit, {year: value}, "calculation", formula)

    from . import compare  # compare reads fact sheets, so it is loaded only when one exists

    for n, p in enumerate(compare.past(sheet), 1):
        unit = sheet.facts[p.id].unit
        add(f"H{2 * n - 1}", f"{sheet.facts[p.id].label}, average of the first three of "
            f"{p.years} years", unit, p.early, f"from {p.id}")
        add(f"H{2 * n}", f"{sheet.facts[p.id].label}, average of the last three of "
            f"{p.years} years", unit, p.late, f"from {p.id}")
    names = ", ".join(p.ticker for p in peers)
    for n, (id, _, _) in enumerate(compare.MEASURES, 1):
        if id in sheet.facts:
            add(f"R{n}", f"{sheet.facts[id].label}, middle figure of the peers {names}",
                sheet.facts[id].unit, compare.peer_median(peers, id), f"{id} of each peer")
    if valuation is None:
        return
    share = sheet.facts["M1"].values[year] / valuation.market
    n = 1
    for rate in valuation.needed:
        for s, name in zip(valuation.scenarios, ("pessimistic", "base", "optimistic"), strict=True):
            for end, amount in zip(("low", "high"), s.values[rate], strict=True):
                add(f"V{n}", f"Estimated value per share, {name} ({s.growth:.1%} yearly growth), "
                    f"for a {rate:.0%} yearly return, {end} end", "USD", amount * share,
                    "docs/valuation-and-comparison.md")
                n += 1
        for end, growth, odds in zip(("easier", "harder"), valuation.needed[rate],
                                     valuation.odds[rate], strict=True):
            add(f"V{n}", f"Yearly growth over ten years that today's price needs for a {rate:.0%} "
                f"yearly return, {end} end", "%", 100 * growth, "solved from M2")
            add(f"V{n + 1}", "Share of past companies of similar size that grew at least as fast "
                f"as V{n}", "%", odds, "The Base Rate Book, exhibit 4")
            n += 2


def confirm(sheet: FactSheet, texts: list[str]) -> list[str]:
    """Latest reported figures that the filing's own tables do not show, to be looked at."""
    year = max(sheet.year_ends)
    seen = set(re.findall(r"\d[\d,]*(?:\.\d+)?", " ".join(texts)))
    return [f"{id} {label}" for id, label, _ in _MILLIONS
            if id in sheet.facts and year in sheet.facts[id].values
            and f"{sheet.facts[id].values[year]:,.0f}" not in seen]


def _days(row: dict) -> int:
    return (date.fromisoformat(row["end"]) - date.fromisoformat(row["start"])).days


def _annual(gaap: dict, name: str, as_of: str) -> dict[str, float]:
    """Value by year end, as last reported in a 10-K filed by ``as_of``."""
    found: dict[str, float] = {}
    for tag in _TAGS[name]:
        rows = [r for unit in gaap.get(tag, {}).get("units", {}).values() for r in unit
                if r["form"] == "10-K" and r["filed"] <= as_of
                and (name in _AT_YEAR_END or ("start" in r and 350 <= _days(r) <= 380))]
        if name == "diluted_shares" and rows:  # older filings are not restated for share splits
            newest = max(r["filed"] for r in rows)
            rows = [r for r in rows if r["filed"] == newest]
        mine = {r["end"]: r["val"] for r in sorted(rows, key=lambda r: r["filed"])}
        found = mine | found
    return found


def fiscal_year(end: str) -> int:
    """The year a fiscal year belongs to.

    A 52/53-week year can end in the first days of January; it is counted
    as the year before, so that it does not share a year with the next one.
    """
    day = date.fromisoformat(end)
    return day.year - 1 if day.month == 1 and day.day <= 7 else day.year


def build(company: dict, ticker: str, as_of: str, price: float | None,
          years: int = 10) -> FactSheet:
    gaap = company["facts"]["us-gaap"]
    raw = {name: _annual(gaap, name, as_of) for name in _TAGS}
    for end, plant in raw["plant_depreciation"].items():
        if end not in raw["depreciation"] and end in raw["intangible_amortization"]:
            raw["depreciation"][end] = plant + raw["intangible_amortization"][end]
    if not raw["net_income"]:
        raise ValueError(f"{ticker}: no yearly net income found")
    newest = max(raw["net_income"])
    if (date.fromisoformat(as_of) - date.fromisoformat(newest)).days > _STALE:
        raise ValueError(f"{ticker}: the latest figures are for the year ended {newest}")
    ends = sorted(raw["net_income"])[-years - 1:]  # one earlier year, for average equity
    by_year = {fiscal_year(end): end for end in ends}
    if len(by_year) < len(ends):
        raise ValueError(f"{ticker}: two fiscal years ended in one calendar year")
    get = {name: {y: raw[name][e] / 1e6 for y, e in by_year.items() if e in raw[name]}
           for name in _TAGS}
    # A revenue of exactly zero from a company with operations is a tagging error, not a figure.
    get["revenue"] = {y: v for y, v in get["revenue"].items() if v}
    shown = sorted(by_year)[-years:]
    sheet = FactSheet(ticker, as_of, {y: by_year[y] for y in shown})

    def add(id: str, label: str, unit: str, values: dict[int, float], **more: str) -> None:
        values = {y: v for y, v in values.items() if y in sheet.year_ends}
        if values:
            sheet.facts[id] = Fact(id, label, unit, values, **more)

    for id, label, name in _MILLIONS:
        add(id, label, "millions" if name == "diluted_shares" else "USD millions", get[name])

    def each(formula, *names: str) -> dict[int, float]:
        common = set.intersection(*(set(get[n]) for n in names))
        found = {}
        for y in sorted(common):
            try:
                found[y] = formula(*(get[n][y] for n in names))
            except ZeroDivisionError:  # a year reported as zero has no ratio
                continue
        return found

    def ratio(id: str, label: str, formula: str, function, *names: str) -> None:
        add(id, label, "%", each(function, *names), source="calculation", formula=formula)

    ratio("C1", "Gross margin", "(N1 - cost of revenue) / N1",
          lambda r, c: 100 * (r - c) / r, "revenue", "cost")
    ratio("C2", "Operating margin", "N2 / N1",
          lambda o, r: 100 * o / r, "operating_income", "revenue")
    equity, income = get["equity"], get["net_income"]
    add("C3", "Return on average equity", "%",
        {y: 200 * income[y] / (equity[y] + equity[y - 1])
         for y in income if y in equity and y - 1 in equity and equity[y] + equity[y - 1] > 0},
        source="calculation", formula="N3 / average of N7 at the start and end of the year")
    revenue = get["revenue"]
    add("C4", "Revenue growth", "%",
        {y: 100 * (revenue[y] / revenue[y - 1] - 1) for y in revenue if y - 1 in revenue},
        source="calculation", formula="N1 / N1 one year earlier - 1")
    add("C5", "Free cash flow", "USD millions",
        each(lambda o, c: o - c, "operating_cash", "capex"),
        source="calculation", formula="N4 - N5")
    every = each(lambda n, d, c: n + d - c, "net_income", "depreciation", "capex")
    add("C6", "Owner earnings if all capital expenditure is maintenance", "USD millions", every,
        source="calculation", formula="N3 + N6 - N5; working capital left out")
    add("C7", "Owner earnings if maintenance equals depreciation", "USD millions",
        {y: income[y] for y in every}, source="calculation",
        formula="N3 + N6 - N6, which equals N3; working capital left out")

    short = get["short_term_debt"]
    add("C8", "Debt without operating leases to net income", "times",
        {y: (debt + short.get(y, 0)) / income[y] for y, debt in get["long_term_debt"].items()
         if income.get(y, 0) > 0}, source="calculation", formula="(N9 + N10) / N3")

    latest = shown[-1]
    sheet.revenue = revenue
    if price is None or "EntityCommonStockSharesOutstanding" not in company["facts"].get("dei", {}):
        return sheet
    covers = [r for r in company["facts"]["dei"]["EntityCommonStockSharesOutstanding"]["units"]
              ["shares"] if r["filed"] <= as_of]
    cover = max(covers, key=lambda r: (r["filed"], r["end"]))
    worth = price * cover["val"] / 1e6
    add("M1", f"Share price at the close on {as_of}", "USD", {latest: price},
        source="Yahoo Finance")
    add("M2", "Market value", "USD millions", {latest: worth}, source="calculation",
        formula=f"M1 x {cover['val'] / 1e6:,.1f} million shares outstanding on {cover['end']}")
    if income[latest] > 0:
        add("M3", "Market value to net income of the latest full fiscal year", "times",
            {latest: worth / income[latest]}, source="calculation", formula="M2 / N3")
    for id, other, label in (("M4", "C6", "all capital expenditure is maintenance"),
                             ("M5", "C7", "maintenance equals depreciation")):
        if latest in every:
            add(id, f"Owner earnings yield if {label}", "%",
                {latest: 100 * sheet.facts[other].values[latest] / worth},
                source="calculation", formula=f"{other} / M2")
    return sheet


_REFERENCE = re.compile(r"\{([NCMHRVLTSK]\d+)@(\d{4})\}")


def references(text: str) -> list[tuple[str, int]]:
    return [(id, int(year)) for id, year in _REFERENCE.findall(text)]


def fill(text: str, sheet: FactSheet) -> str:
    """Replace each ``{N1@2026}`` by the figure; one that does not exist is left to be seen."""
    def figure(match: re.Match) -> str:
        fact = sheet.facts.get(match[1])
        year = int(match[2])
        return fact.show(year) if fact and year in fact.values else match[0]
    return _REFERENCE.sub(figure, text)
