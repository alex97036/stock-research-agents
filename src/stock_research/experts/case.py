"""Everything worked out by program about one company, shared by every expert."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from ..rag.edgar import ciks
from . import compare, model, peers, quarters, snapshot
from .compare import Comparison
from .engine import Ask
from .facts import FactSheet, add_context, confirm
from .report import comparisons_for_model
from .research import Research
from .snapshot import Snapshot
from .valuation import Valuation, value


@dataclass
class Case:
    ticker: str
    as_of: str
    price_day: str
    snap: Snapshot
    chosen: list[dict] = field(default_factory=list)  # peers asked for
    peers: list[FactSheet] = field(default_factory=list)  # those whose figures could be used
    tests: list[Comparison] = field(default_factory=list)
    valuation: Valuation | None = None
    decided: dict[str, str] = field(default_factory=dict)
    unconfirmed: list[str] = field(default_factory=list)
    history_gaps: list[str] = field(default_factory=list)
    background: str = ""

    @property
    def sheet(self) -> FactSheet:
        return self.snap.sheet


def open_case(ticker: str, as_of: str, data: Path) -> Case:
    quote = model.price(ticker, as_of)
    snap = snapshot.load(ticker, as_of, data, quote["price"])
    snapshot.add_latest(snap)
    return Case(ticker, as_of, quote["day"], snap)


def add_comparisons(case: Case, ask: Ask, research: Research, data: Path,
                    named: str | None) -> None:
    """Peers, the valuation and the verdicts that rest on them. ``named`` lists peers by ticker."""
    known = ciks(data / "facts")
    if named:
        case.chosen = [{"ticker": t, "name": t, "named_in_report": False, "why": "由使用者指定。"}
                       for t in named.split(",")]
    else:
        case.chosen = research.saved.get("peers") or peers.choose(ask, case.ticker, research.filing,
                                                                  known)
    research.saved["peers"] = case.chosen
    research.save()
    case.peers = peers.load([p["ticker"] for p in case.chosen], case.as_of, known, data / "facts",
                            model.price)
    sheet, snap = case.sheet, case.snap
    case.unconfirmed = confirm(sheet, [p.text for p in research.filing])
    earnings = snap.owner_earnings()
    if "M2" in sheet.facts and earnings:
        case.valuation = value(sheet.facts["M2"].values[max(sheet.year_ends)], earnings,
                               sheet.revenue)
    case.tests = compare.comparisons(sheet, case.peers)
    case.decided = compare.verdicts(case.tests) | {
        "margin_of_safety": snap.price.principle() if snap.price else "unclear"}
    add_context(sheet, case.peers, case.valuation)
    case.history_gaps = quarters.add(sheet, [p["ticker"] for p in case.chosen],
                                     data / "history.sqlite")
    case.background = "\n\n".join(part for part in (
        comparisons_for_model(case.tests, sheet, case.peers), quarters.for_model(sheet),
        snapshot.for_model(snap)) if part)
