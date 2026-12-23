"""Compare a company with its own past, with others in its trade, and with a published standard."""

from __future__ import annotations

from dataclasses import dataclass
from statistics import mean, median

from .facts import FactSheet

# Fact id, name, and whether a higher figure is better (None: shown without a judgement).
MEASURES = (("C4", "營收成長率", True), ("C1", "毛利率", True), ("C2", "營業利益率", True),
            ("C3", "股東權益報酬率", True), ("C8", "負債相對淨利", False),
            ("M3", "市值相對淨利", None))


@dataclass(frozen=True)
class Comparison:
    """One yes-or-no comparison that a principle's verdict counts."""

    principle: str
    name: str
    good: bool
    detail: str


@dataclass(frozen=True)
class Past:
    id: str
    name: str
    years: int
    early: float  # average of the first three years
    late: float  # average of the last three
    lowest: float
    highest: float
    better: bool | None


def past(sheet: FactSheet) -> list[Past]:
    found = []
    for id, name, higher in MEASURES:
        values = sheet.facts[id].values if id in sheet.facts else {}
        if len(values) < 6:  # the two groups of three years must not overlap
            continue
        series = [values[y] for y in sorted(values)]
        early, late = mean(series[:3]), mean(series[-3:])
        better = None if higher is None or early == late else (late > early) == higher
        found.append(Past(id, name, len(series), early, late, min(series), max(series), better))
    return found


def latest(sheet: FactSheet, id: str) -> float | None:
    fact = sheet.facts.get(id)
    return fact.values.get(max(sheet.year_ends)) if fact else None


def peer_median(peers: list[FactSheet], id: str) -> float | None:
    """The middle figure of those that report it; at least two are needed."""
    values = [v for p in peers if (v := latest(p, id)) is not None]
    return median(values) if len(values) >= 2 else None


def comparisons(sheet: FactSheet, peers: list[FactSheet]) -> list[Comparison]:
    made = []
    by_id = {p.id: p for p in past(sheet)}
    for id, name, higher, unit in (("C3", "股東權益報酬率", True, "%"),
                                   ("C8", "負債相對淨利", False, " 倍")):
        if id in by_id and by_id[id].better is not None:
            p = by_id[id]
            made.append(Comparison("returns_and_debt", f"{name}對照過去", p.better,
                             f"最早三年平均 {p.early:.1f}{unit}，最近三年平均 {p.late:.1f}{unit}"))
        own, middle = latest(sheet, id), peer_median(peers, id)
        if own is not None and middle is not None:
            made.append(Comparison("returns_and_debt", f"{name}對照同業", (own > middle) == higher,
                             f"公司 {own:.1f}{unit}，同業中位數 {middle:.1f}{unit}"))
    returns = list(sheet.facts["C3"].values.values()) if "C3" in sheet.facts else []
    if len(returns) >= 8:
        made.append(Comparison("returns_and_debt", "股東權益報酬率對照股東信引述的標準",
                         mean(returns) > 20 and min(returns) >= 15,
                         f"{len(returns)} 年平均 {mean(returns):.1f}%，最低 {min(returns):.1f}%"))
    careful = sheet.facts["C6"].values if "C6" in sheet.facts else {}
    cash = sheet.facts["C5"].values if "C5" in sheet.facts else {}
    if len(careful) >= 6:
        series = [careful[y] for y in sorted(careful)]
        both = [y for y in careful if y in cash]
        money, earned = sum(cash[y] for y in both), sum(careful[y] for y in both)
        made += [
            Comparison("owner_earnings", "每年均為正", min(series) > 0,
                 f"{len(series)} 年中最低為 {min(series) / 100:,.1f} 億美元"),
            Comparison("owner_earnings", "最近三年高於最早三年", mean(series[-3:]) > mean(series[:3]),
                 f"平均由 {mean(series[:3]) / 100:,.1f} 億美元變為"
                 f" {mean(series[-3:]) / 100:,.1f} 億美元"),
            Comparison("owner_earnings", "自由現金流合計不低於業主盈餘合計", money >= earned,
                 f"自由現金流 {money / 100:,.1f} 億美元，業主盈餘 {earned / 100:,.1f} 億美元")]
    return made


def verdicts(made: list[Comparison]) -> dict[str, str]:
    """Verdicts on the two principles that figures settle."""
    decided = {}
    for principle, least, enough in (("returns_and_debt", 3, 4), ("owner_earnings", 3, 3)):
        own = [t for t in made if t.principle == principle]
        good = sum(t.good for t in own)
        decided[principle] = ("unclear" if len(own) < least else "met" if good >= enough else
                              "not_met" if good <= 1 else "mixed")
    return decided
