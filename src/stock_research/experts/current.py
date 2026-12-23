"""The latest quarter, official events, and a plain price for what a company earns now.

The rules are written down in docs/quality-and-price.md. No model is used.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from datetime import date, timedelta

FLOWS = {
    "revenue": ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax"],
    "gross_profit": ["GrossProfit"],
    "cost": ["CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfGoodsSold"],
    "operating_income": ["OperatingIncomeLoss"],
    "interest": ["InterestExpense", "InterestExpenseNonoperating", "InterestExpenseDebt"],
    "tax": ["IncomeTaxExpenseBenefit"],
    "net_income": ["NetIncomeLoss", "NetIncomeLossAvailableToCommonStockholdersBasic", "ProfitLoss"],
    "operating_cash": ["NetCashProvidedByUsedInOperatingActivities"],
    "capex": ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"],
    "depreciation": ["DepreciationDepletionAndAmortization",
                     "DepreciationAmortizationAndAccretionNet", "DepreciationAndAmortization"],
}
BALANCES = {
    "cash": ["CashAndCashEquivalentsAtCarryingValue"],
    "receivables": ["AccountsReceivableNetCurrent", "ReceivablesNetCurrent"],
    "inventory": ["InventoryNet"],
    "debt": ["LongTermDebt", "LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities"],
    "debt_later": ["LongTermDebtNoncurrent", "LongTermDebtAndCapitalLeaseObligations"],
    "debt_soon": ["LongTermDebtCurrent", "LongTermDebtAndCapitalLeaseObligationsCurrent",
                  "DebtCurrent"],
    "short_debt": ["ShortTermBorrowings", "CommercialPaper"],
    "leases": ["FinanceLeaseLiability"],
    "leases_later": ["FinanceLeaseLiabilityNoncurrent"],
    "leases_soon": ["FinanceLeaseLiabilityCurrent"],
}
MULTIPLES = (15, 20, 25)
FAIR = 20
_DISCOUNT = {"低": 0.0, "中": 0.15, "高": 0.30}
_FALL = 10  # points of operating margin within one year
_EVENT_DAYS = 180
_ITEMS = {"1.03": "破產或接管", "2.04": "債務提前到期", "2.06": "重大資產減損",
          "3.01": "可能下市", "4.01": "更換會計師", "4.02": "先前財報不可採信",
          "5.02": "董事或高階主管異動"}
_NOT_EFFECTIVE = re.compile(
    r"disclosure controls and procedures.{0,300}?\b(?:were|are) not effective", re.IGNORECASE | re.DOTALL)


@dataclass(frozen=True)
class Event:
    filed: str
    what: str
    url: str
    grave: bool  # puts the published figures themselves in doubt


@dataclass
class Current:
    """USD millions; ``year`` sums the last four quarters."""

    end: str
    year: dict[str, float] = field(default_factory=dict)
    quarter: dict[str, float] = field(default_factory=dict)
    quarter_before: dict[str, float] = field(default_factory=dict)  # same quarter last year
    balance: dict[str, float] = field(default_factory=dict)
    balance_before: dict[str, float] = field(default_factory=dict)

    def core(self, period: dict[str, float]) -> float | None:
        """Operating income less interest, after tax: gains on investments are left out."""
        if "operating_income" not in period or "tax" not in self.year:
            return None
        before_tax = self.year["net_income"] + self.year["tax"]
        rate = min(max(self.year["tax"] / before_tax, 0), 0.35) if before_tax > 0 else 0.0
        interest = period.get("interest", self.year.get("interest", 0) / 4
                              if period is self.quarter else 0)
        return (period["operating_income"] - interest) * (1 - rate)

    def debt(self) -> float | None:
        b = self.balance
        if not {"debt", "debt_later"} & set(b):
            return None
        long = b.get("debt", b.get("debt_later", 0) + b.get("debt_soon", 0))
        leases = b.get("leases", b.get("leases_later", 0) + b.get("leases_soon", 0))
        return long + b.get("short_debt", 0) + leases


def _day(text: str) -> date:
    return date.fromisoformat(text)


def _near(a: str, b: str, days: int = 10) -> bool:
    return abs((_day(a) - _day(b)).days) <= days


def latest(company: dict, as_of: str) -> Current:
    gaap = company["facts"]["us-gaap"]

    def rows(tags: list[str]) -> list[dict[tuple, float]]:
        """For each tag, value by (start, end) as last reported by ``as_of``."""
        found = []
        for tag in tags:
            values = {}
            for unit in gaap.get(tag, {}).get("units", {}).values():
                for r in sorted(unit, key=lambda r: r["filed"]):
                    if r["form"] in ("10-K", "10-Q") and r["filed"] <= as_of:
                        values[r.get("start"), r["end"]] = r["val"] / 1e6
            found.append(values)
        return found

    flows = {name: rows(tags) for name, tags in FLOWS.items()}
    end = max(e for values in flows["net_income"] for s, e in values if s)
    made = Current(end)

    def length(key: tuple) -> int:
        return (_day(key[1]) - _day(key[0])).days

    def pick(values: dict, last: str, low: int, high: int) -> tuple | None:
        keys = [k for k in values if k[0] and _near(k[1], last) and low <= length(k) <= high]
        return min(keys, key=lambda k: abs(length(k) - (low + high) / 2)) if keys else None

    year_ago = str(_day(end) - timedelta(days=364))
    for name, tags in flows.items():
        for values in tags:
            if not any(s and _near(e, end) for s, e in values):
                continue
            full = pick(values, end, 350, 380)
            if full:
                made.year[name] = values[full]
            else:  # last full year + this year so far - the same part of last year
                fulls = [k for k in values if k[0] and 350 <= length(k) <= 380 and k[1] < end]
                if fulls:
                    last = max(fulls, key=lambda k: k[1])
                    so_far = [k for k in values if k[0] and _near(k[1], end)
                              and 0 < (_day(k[0]) - _day(last[1])).days < 10]
                    if so_far:
                        now = so_far[0]
                        before = [k for k in values if k[0] == last[0]
                                  and abs(length(k) - length(now)) < 10]
                        if before:
                            made.year[name] = values[last] + values[now] - values[before[0]]
            for target, last in ((made.quarter, end), (made.quarter_before, year_ago)):
                key = pick(values, last, 75, 125)
                whole = pick(values, last, 350, 380)
                if key:
                    target[name] = values[key]
                elif whole:  # the fourth quarter is not reported by itself
                    part = [k for k in values if k[0] == whole[0] and 240 <= length(k) <= 290]
                    if part:
                        target[name] = values[whole] - values[part[0]]
            break
    for name, tags in BALANCES.items():
        for target, last in ((made.balance, end), (made.balance_before, year_ago)):
            for values in rows(tags):
                keys = [k for k in values if k[0] is None and _near(k[1], last)]
                if keys:
                    target[name] = values[keys[0]]
                    break
    for period in (made.year, made.quarter, made.quarter_before):
        if "gross_profit" not in period and {"revenue", "cost"} <= set(period):
            period["gross_profit"] = period["revenue"] - period["cost"]
    return made


def controls_failed(document: str) -> bool:
    """Whether a 10-Q or 10-K says its own disclosure controls did not work."""
    text = html.unescape(re.sub(r"<[^>]+>", " ", document))
    return bool(_NOT_EFFECTIVE.search(re.sub(r"\s+", " ", text)))


def events(submissions: dict, as_of: str) -> list[Event]:
    """Notices to the SEC in the last half-year that an owner should know about."""
    recent = submissions["filings"]["recent"]
    since = str(_day(as_of) - timedelta(days=_EVENT_DAYS))
    found = []
    for form, filed, accession, document, items in zip(
            recent["form"], recent["filingDate"], recent["accessionNumber"],
            recent["primaryDocument"], recent["items"], strict=True):
        if not since <= filed <= as_of:
            continue
        url = (f"https://www.sec.gov/Archives/edgar/data/{int(submissions['cik'])}/"
               f"{accession.replace('-', '')}/{document}")
        if form.startswith("NT 10"):
            found.append(Event(filed, f"延遲申報財報（{form}）", url, True))
        elif form.startswith("8-K"):
            for item in items.split(","):
                if item in _ITEMS:
                    found.append(Event(filed, _ITEMS[item], url, item == "4.02"))
    return sorted(found, key=lambda e: e.filed)


@dataclass(frozen=True)
class Price:
    close: float
    earned: tuple[float, float]  # core earnings per share: four quarters, latest quarter x 4
    uncertainty: str
    why: str

    @property
    def fair(self) -> tuple[float, float]:
        low, high = sorted(self.earned)
        return FAIR * low, FAIR * high

    @property
    def bargain(self) -> float:
        return self.fair[0] * (1 - _DISCOUNT[self.uncertainty])

    def verdict(self) -> str:
        low, high = self.fair
        if self.close > high:
            return "高估"
        if self.close >= low:
            return "大致合理"
        return "低估" if self.close <= self.bargain else "低於合理價，但折價不足以補償風險"

    def explain(self) -> str:
        low, high = self.fair
        return (f"{self.verdict()}。目前股價為 {self.close:,.2f} 美元，合理價約 {low:,.0f} 至 "
                f"{high:,.0f} 美元（每股本業獲利的 {FAIR} 倍）。不確定性為{self.uncertainty}"
                f"（{self.why}），因此低於 {self.bargain:,.0f} 美元才視為低估。")

    def against_own(self, median: float | None) -> str:
        """The price against the company's own usual multiple; it does not change the verdict."""
        if median is None or self.earned[0] <= 0:
            return ""
        now = self.close / self.earned[0]
        place = "低於" if now < median else "高於"
        return (f"以近四季每股本業獲利計，目前本益比約 {now:.1f} 倍，{place}自身過去十年的中位數 "
                f"{median:.1f} 倍。此項只說明價格相對自身過去的位置，不改變上述判定。")

    def principle(self) -> str:
        return {"高估": "not_met", "低估": "met"}.get(self.verdict(), "mixed")


def price(now: Current, shares: float, close: float, margins: dict[int, float],
          grave: list[str]) -> Price | None:
    """``shares`` in millions, ``margins`` by fiscal year, ``grave`` the doubts on the figures."""
    year, quarter = now.core(now.year), now.core(now.quarter)
    if year is None or quarter is None or min(year, quarter) <= 0:
        return None
    falls = {y: margins[y - 1] - margins[y] for y in margins if y - 1 in margins}
    worst = max(falls, key=falls.get) if falls else None
    if grave:
        level, why = "高", "；".join(dict.fromkeys(grave))
    elif worst and falls[worst] >= _FALL:
        level, why = "中", f"營業利益率曾於 {worst} 年下降 {falls[worst]:.1f} 個百分點"
    else:
        level, why = "低", "未發現上述事件或劇烈波動"
    return Price(close, (year / shares, 4 * quarter / shares), level, why)
