"""Yearly figures from 10-K filings, as an investor could read them on a given day.

The quarterly database in ``history`` answers "what did the latest quarter show"; the tech
validation compares fiscal years, as most of the studies it follows do. No model is used.
"""

from __future__ import annotations

from datetime import date

from ..history.store import BALANCE_TAGS, FLOW_TAGS

FLOWS = {
    **{k: v for k, v in FLOW_TAGS.items() if k != "revenue"},
    "revenue": [*FLOW_TAGS["revenue"], "RevenueFromContractWithCustomerIncludingAssessedTax",
                "SalesRevenueServicesNet"],
    "pretax": ["IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
               "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments",
               "IncomeLossFromContinuingOperationsBeforeIncomeTaxesDomestic"],
    "cost": [*FLOW_TAGS["cost"], "CostOfGoodsAndServiceExcludingDepreciationDepletionAndAmortization",
             "CostOfServicesExcludingDepreciationDepletionAndAmortization"],
    "capex": [*FLOW_TAGS["capex"], "PaymentsToAcquireOtherPropertyPlantAndEquipment"],
    # Depreciation alone, without amortization, only where nothing wider is tagged.
    "depreciation": [*FLOW_TAGS["depreciation"], "Depreciation"],
    "rnd": ["ResearchAndDevelopmentExpense",
            "ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost",
            "ResearchAndDevelopmentExpenseSoftwareExcludingAcquiredInProcessCost"],
    "sga": ["SellingGeneralAndAdministrativeExpense"],
    "stock_pay": ["ShareBasedCompensation", "AllocatedShareBasedCompensationExpense"],
}
SHARES = {"diluted_shares": ["WeightedAverageNumberOfDilutedSharesOutstanding",
                              "WeightedAverageNumberOfShareOutstandingBasicAndDiluted"]}
BALANCES = {
    **BALANCE_TAGS,
    "cash": ["CashAndCashEquivalentsAtCarryingValue",
             "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"],
    "short_investments": ["ShortTermInvestments", "AvailableForSaleSecuritiesDebtSecuritiesCurrent",
                          "AvailableForSaleSecuritiesCurrent", "MarketableSecuritiesCurrent"],
    "assets": ["Assets"],
    "current_assets": ["AssetsCurrent"],
    "current_liabilities": ["LiabilitiesCurrent"],
    "liabilities": ["Liabilities"],
    "retained": ["RetainedEarningsAccumulatedDeficit"],
    "goodwill": ["Goodwill"],
    "ppe": ["PropertyPlantAndEquipmentNet"],
}
_YEARLY = {"10-K", "10-K/A"}
_YEAR = range(330, 381)  # days: 52- and 53-week years
_NEAR = 10  # days: later filings may date the same year end a few days off


def _days(a: str, b: str) -> int:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def yearly(company: dict, as_of: str) -> dict[str, dict[str, float]]:
    """Fiscal year end -> item -> value, from 10-K filings filed on or before ``as_of``.

    For each item the first tag in the list that gives the year is used, at its latest filing by
    ``as_of``; restatements known by then therefore replace earlier figures.
    """
    gaap = company["facts"].get("us-gaap", {})

    def rows(tag: str, unit: str, flow: bool) -> list[dict]:
        return [r for r in gaap.get(tag, {}).get("units", {}).get(unit, [])
                if r["form"] in _YEARLY and r["filed"] <= as_of and ("start" in r) == flow
                and (not flow or _days(r["start"], r["end"]) in _YEAR)]

    first: dict[str, str] = {}  # year end -> first filed
    for tag in FLOWS["revenue"] + FLOWS["net_income"]:
        for r in rows(tag, "USD", True):
            first[r["end"]] = min(r["filed"], first.get(r["end"], "9999"))
    ends: list[str] = []
    for end in sorted(first, key=lambda e: (first[e], e)):
        if not any(abs(_days(kept, end)) <= _NEAR for kept in ends):
            ends.append(end)
    ends.sort()

    def year_of(end: str) -> str | None:
        return next((kept for kept in ends if abs(_days(kept, end)) <= _NEAR), None)

    found: dict[str, dict[str, float]] = {end: {} for end in ends}
    for tags, unit, flow in ((FLOWS, "USD", True), (SHARES, "shares", True),
                             (BALANCES, "USD", False)):
        for item, names in tags.items():
            for tag in names:
                latest: dict[str, tuple[str, float]] = {}
                for r in rows(tag, unit, flow):
                    end = year_of(r["end"])
                    if end and (end not in latest or r["filed"] >= latest[end][0]):
                        latest[end] = r["filed"], r["val"]
                for end, (_, value) in latest.items():
                    found[end].setdefault(item, value)
    previous: dict[str, float] = {}
    for end in ends:
        figures = found[end]
        if "operating_income" not in figures and "pretax" in figures:
            figures["operating_income"] = figures["pretax"] + figures.get("interest", 0.0)
            figures["estimated"] = figures.get("estimated", 0) | 1
        if "capex" not in figures and {"ppe", "depreciation"} <= figures.keys() and "ppe" in previous:
            figures["capex"] = max(figures["ppe"] - previous["ppe"] + figures["depreciation"], 0.0)
            figures["estimated"] = figures.get("estimated", 0) | 2
        previous = figures
        if "gross_profit" not in figures and {"revenue", "cost"} <= figures.keys():
            figures["gross_profit"] = figures["revenue"] - figures["cost"]
        figures["total_debt"] = total_debt(figures)
    return {end: figures for end, figures in found.items() if "revenue" in figures}


# Bits of ``estimated``: operating income as income before tax plus interest; capital spending as
# the change in net property plus depreciation (for companies that tag it under their own name).
ESTIMATED = {1: "operating income", 2: "capital spending"}


def total_debt(f: dict[str, float]) -> float:
    """Borrowings due later and soon; none tagged is taken as none, which is common in tech."""
    short = f.get("short_debt", 0.0)
    if "debt_later" in f:
        return f["debt_later"] + f.get("debt_soon", 0.0) + short
    return f.get("debt", 0.0) + short


def merged(companies: list[dict], as_of: str) -> dict[str, dict[str, float]]:
    """One company that changed its SEC number (Google to Alphabet): later filers win a year."""
    years: dict[str, dict[str, float]] = {}
    for company in companies:
        for end, figures in yearly(company, as_of).items():
            same = next((e for e in years if abs(_days(e, end)) <= _NEAR), None)
            if same:
                del years[same]
            years[end] = figures
    return dict(sorted(years.items()))
