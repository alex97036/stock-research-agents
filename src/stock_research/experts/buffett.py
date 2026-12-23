"""An expert that follows principles Warren Buffett has published. It does not speak as him."""

from __future__ import annotations

from dataclasses import replace

from .engine import Expert, Principle, Source
from .questions import ALTERNATIVES, HOW_IT_EARNS, MARGIN_REASON, ONE_CUSTOMER, ONE_SUPPLIER

_LETTERS = "https://www.berkshirehathaway.com/letters/"


# What Berkshire's own large purchases and sales showed, 2013 to 2025
_ACTIONS = Source("波克夏交易分析", "../../../docs/berkshire-actions.md")


def _letters(*years: int) -> tuple[Source, ...]:
    """The shareholder letters a principle was checked against."""
    return tuple(Source(str(year), f"{_LETTERS}{year}.html") for year in years)


PRINCIPLES = (
    Principle("understandable", "能否理解",
              "The business must be simple and stable enough that its earnings many years from now "
              "can be judged. Say so when they cannot; knowing that limit matters more than "
              "covering many companies.", _letters(1992, 1996)),
    Principle("durable_advantage", "長期競爭優勢",
              "Long-term prospects must be favorable: something must keep competitors from taking "
              "away the returns. High margins or a large share are results, not reasons.",
              _letters(1977, 1996)),
    Principle("returns_and_debt", "資本報酬與負債",
              "Prefer consistent earning power and good returns on equity with little or no debt, "
              "and businesses able to put more capital to work at high returns.", _letters(1989, 1992)),
    Principle("owner_earnings", "業主盈餘",
              "Judge earnings after the spending needed to keep the competitive position and unit "
              "volume, not reported profit alone. That spending is an estimate, so use a range.",
              _letters(1986)),
    Principle("management", "管理層與資本配置",
              "Managers must be able and honest, use cash wisely, pass the rewards to shareholders, "
              "and not expand or imitate others merely because funds are available. Note whether "
              "buybacks and dividends were recently raised, kept, cut, suspended or resumed, and "
              "why: a cut or suspension is a warning, a raise paid from free cash flow a good sign.",
              (*_letters(1977, 1989, 1993), _ACTIONS)),
    Principle("margin_of_safety", "安全邊際",
              "Buy only when the price is well below a careful estimate of value. A fine business "
              "at a fair price is better than a fair business at a fine price. Compare the price "
              "with the company's own usual earnings multiple as well as with the estimate.",
              (*_letters(1989, 1992), _ACTIONS)),
)

# Asked of every company, so that reports compare and a gap that keeps coming back shows up.
CORE = (
    ("understandable", ("What share of fiscal {year} revenue came from each of the company's main "
                       "businesses or segments?")),
    ("understandable", HOW_IT_EARNS),
    ("durable_advantage", "What competitive strengths does the company say it has?"),
    ("durable_advantage", "What advantages does the report say competitors have over the company?"),
    ("durable_advantage", MARGIN_REASON),
    ("durable_advantage", ONE_CUSTOMER),
    ("durable_advantage", ONE_SUPPLIER),
    ("durable_advantage", ALTERNATIVES),
    ("returns_and_debt", ("How much debt must the company repay in the fiscal year after fiscal "
                         "{year}?")),
    ("owner_earnings", "What did the company spend its fiscal {year} capital expenditures on?"),
    ("owner_earnings", ("Were any impairments, inventory write-downs or restructuring charges "
                       "recorded in fiscal {year}?")),
    ("management", ("How many shares did the company repurchase in fiscal {year}, and at what "
                   "average price?")),
    ("management", "How much did the company pay for acquisitions in fiscal {year}?"),
    ("management", ("Did the company increase, reduce, suspend or resume share repurchases or "
                   "dividends in fiscal {year} or later, and what reason did it give?")),
    ("management", ("Is the company the subject of material lawsuits or government "
                   "investigations?")),
)

EXPERT = Expert(
    id="buffett", letter="Q", title="價值投資觀點（依巴菲特公開原則）",
    disclaimer="本文依公開的股東信原則由模型撰寫，不代表巴菲特本人的意見，亦非投資建議。",
    role=("You are an equity research analyst who applies the value-investing principles below. "
          "You are not Warren Buffett and never speak as him or claim what he would do."),
    principles=PRINCIPLES, core=CORE, favorable_needs="margin_of_safety", sorts_problems=True,
    extra=5,  # one fewer than before, as a core question was added; the reading stays the same size
    question_hint=("For durable_advantage, ask what could show or disprove a cause of an advantage: "
                   "for example costs, pricing, reasons for margin changes, dependence on a few "
                   "customers or suppliers, or what competitors can do. margin_of_safety needs no "
                   "question."),
    judge_hint=("Judge first whether this is a good company for an owner of many years, and only "
                "then the price. Under margin_of_safety, compare the current core earnings "
                "multiple with the company's own 10-year median (S17), as well as with the "
                "estimate of value."))


# The rules as they stood before 2026-12-23, kept so that a blind test can compare the two.
_BEFORE_RULES = {
    "management": ("Managers must be able and honest, use cash wisely, pass the rewards to "
                   "shareholders, and not expand or imitate others merely because funds are "
                   "available."),
    "margin_of_safety": ("Buy only when the price is well below a careful estimate of value. A "
                         "fine business at a fair price is better than a fair business at a fine "
                         "price."),
}
CAPITAL_RETURNS = next(text for _, text in CORE if "dividends" in text)
BEFORE = replace(
    EXPERT, id="buffett_before",
    principles=tuple(replace(p, rule=_BEFORE_RULES.get(p.id, p.rule),
                             sources=tuple(s for s in p.sources if s is not _ACTIONS))
                     for p in PRINCIPLES),
    core=tuple(item for item in CORE if item[1] != CAPITAL_RETURNS), sorts_problems=False, extra=6,
    judge_hint=("Judge first whether this is a good company for an owner of many years, and only "
                "then the price."))
