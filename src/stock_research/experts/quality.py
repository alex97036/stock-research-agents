"""Six standards for a good company that grows. Rules: docs/quality-and-price.md."""

from __future__ import annotations

from dataclasses import dataclass
from statistics import mean

from .current import Current
from .facts import FactSheet


@dataclass(frozen=True)
class Standard:
    name: str
    result: str  # 符合, 不符合, 資料不足, 有疑慮 or 需由專家判斷
    detail: str


def _judge(name: str, good: bool, detail: str) -> Standard:
    return Standard(name, "符合" if good else "不符合", detail)


def standards(sheet: FactSheet, now: Current, grave: list[str]) -> list[Standard]:
    made = []

    def values(id: str) -> list[float]:
        fact = sheet.facts.get(id)
        return [fact.values[y] for y in sorted(fact.values)] if fact else []

    name = "1. 持續成長"
    years = sorted(sheet.revenue)
    new, old = now.quarter.get("revenue"), now.quarter_before.get("revenue")
    if len(years) >= 6 and new and old:
        span = years[-1] - years[0]
        rate = 100 * ((sheet.revenue[years[-1]] / sheet.revenue[years[0]]) ** (1 / span) - 1)
        recent = 100 * (new / old - 1)
        made.append(_judge(name, rate >= 10 and recent > 0,
                           f"{span} 年營收平均每年成長 {rate:.1f}%；最新一季較去年同季 {recent:+.1f}%"))
    else:
        made.append(Standard(name, "資料不足", "缺少長期或最新一季的營收"))

    name = "2. 守得住利潤"
    label, margins = next(((label, v) for label, id in (("毛利率", "C1"), ("營業利益率", "C2"))
                           if len(v := values(id)) >= 6), ("", []))
    if margins:
        early, late = mean(margins[:3]), mean(margins[-3:])
        made.append(_judge(name, late >= early - 1,
                           f"{label}最早三年平均 {early:.1f}%，最近三年平均 {late:.1f}%"))
    else:
        made.append(Standard(name, "資料不足", "缺少六年以上的利潤率"))

    name = "3. 善用資金"
    returns = values("C3")
    if len(returns) >= 6:
        made.append(_judge(name, mean(returns) > 20 and min(returns) >= 15,
                           f"{len(returns)} 年股東權益報酬率平均 {mean(returns):.1f}%，"
                           f"最低 {min(returns):.1f}%"))
    else:
        made.append(Standard(name, "資料不足", "缺少六年以上的股東權益報酬率"))

    name = "4. 收到現金"
    cash = sheet.facts["C5"].values if "C5" in sheet.facts else {}
    income = sheet.facts["N3"].values if "N3" in sheet.facts else {}
    both = [y for y in cash if y in income]
    if len(both) >= 5:
        earned = sum(income[y] for y in both)
        share = 100 * sum(cash[y] for y in both) / earned if earned > 0 else 0
        lowest = min(cash[y] for y in both) / 100
        made.append(_judge(name, lowest > 0 and share >= 70,
                           f"{len(both)} 年自由現金流合計為淨利的 {share:.0f}%，"
                           f"最低一年 {lowest:,.1f} 億美元"))
    else:
        made.append(Standard(name, "資料不足", "缺少五年以上的自由現金流"))

    name = "5. 撐得過壞年頭"
    debt, core, held = now.debt(), now.core(now.year), now.balance.get("cash")
    if debt is not None and core is not None and held is not None:
        made.append(_judge(name, held >= debt or (core > 0 and debt < 3 * core),
                           f"{now.end} 現金 {held / 100:,.1f} 億美元，負債 {debt / 100:,.1f} 億美元，"
                           f"近四季本業獲利 {core / 100:,.1f} 億美元"))
    else:
        made.append(Standard(name, "資料不足", "最新一季缺少負債、現金或本業獲利"))

    made.append(Standard("6. 未來成長與管理層可信", "有疑慮" if grave else "需由專家判斷",
                         "；".join(dict.fromkeys(grave)) or "無法只由數字判定"))
    return made
