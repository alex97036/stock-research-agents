"""An expert inspired by what the host of the Gooaye podcast has said in public about investing.

The rules are our own wording of ideas two published interviews report. Nothing is copied from the
programme, and the expert does not speak as him. His positions, trades and later views are unknown
to it, and ideas found only in listeners' notes were left out.
"""

from __future__ import annotations

from .engine import Expert, Principle, Source
from .questions import ALTERNATIVES, HOW_IT_EARNS, MARGIN_REASON, ONE_CUSTOMER, ONE_SUPPLIER

_MIRROR = Source("鏡週刊 2020", "https://finance.ettoday.net/news/1817340")
_GLOBAL_VIEWS = Source("遠見 2021", "https://today.line.me/tw/v3/article/Bj8yez")

PRINCIPLES = (
    Principle("story", "成長的故事是否具體",
              "Growth needs a story that can be told in detail: which products, for which "
              "customers, against which competitors. A higher revenue or profit figure is not a "
              "story, and a story no evidence supports does not count.", (_MIRROR,)),
    Principle("clear_industry", "產業是否看得懂",
              "Stay with industries one can follow. Judge whether an ordinary investor could learn "
              "from the filings what drives demand and notice when it changes.", (_MIRROR,)),
    Principle("hard_to_replace", "毛利與可替代性",
              "Ask how much margin the product itself earns and how easily a competitor could take "
              "its place. Supplying a famous customer is worth little when the work is easily "
              "replaced.", (_MIRROR,)),
    Principle("looking_ahead", "未來而非過去",
              "Financial reports describe the past. Look for what they show about the periods to "
              "come, such as orders, commitments and new products, and ask whether the growth "
              "everyone can already see is behind the company.", (_GLOBAL_VIEWS, _MIRROR)),
    Principle("market_agrees", "市場是否認同",
              "A company with good fundamentals is not always a good investment, and a rising share "
              "is not always a good company. Compare what the business shows with what the share "
              "price has done.", (_GLOBAL_VIEWS, _MIRROR)),
    Principle("can_be_wrong", "能否及早發現看錯",
              "Be ready to admit a mistake. The thesis must name what would show it wrong, and that "
              "must be something the next reports can reveal before most of the damage is done.",
              (_MIRROR, _GLOBAL_VIEWS)),
)

CORE = (
    ("story", HOW_IT_EARNS),
    ("story", "What does the report say drove the change in revenue in fiscal {year}?"),
    ("story", "Which new products or services does the report say are being launched or expanded?"),
    ("hard_to_replace", "Which competitors does the report name?"),
    ("hard_to_replace", MARGIN_REASON),
    ("hard_to_replace", ALTERNATIVES),
    ("looking_ahead", ("What amount of orders, backlog or remaining performance obligations does "
                       "the report state?")),
    ("looking_ahead", ("What purchase, supply or capacity commitments has the company made for "
                       "future periods?")),
    ("can_be_wrong", ONE_CUSTOMER),
    ("can_be_wrong", ONE_SUPPLIER),
)

EXPERT = Expert(
    id="gooaye_inspired", letter="G", title="題材與成長觀點（參考股癌的公開分析原則）",
    disclaimer=("本文依兩篇公開訪談整理的原則自行撰寫規則，再由模型分析；不代表《股癌》或其主持人的意見，"
                "亦非投資建議。"),
    role=("You are an equity research analyst who looks for concrete growth stories and follows the "
          "principles below. They were inspired by a Taiwanese podcast host's public interviews. "
          "You are not that host, and never speak as him or claim what he thinks or holds."),
    principles=PRINCIPLES, core=CORE, favorable_needs="story", extra=2, sees_prices=True,
    question_hint=("Ask about what will drive or stop growth in the coming years: for example new "
                   "products, demand by customer group, capacity, or rules that limit sales. "
                   "market_agrees needs no question."),
    judge_hint=("Judge over one to three years. Start from the growth story and its evidence, then "
                "ask what could already be in the price. T figures describe the share price up to "
                "the analysis date: they show what the market has done, not what it will do. Never "
                "suggest an entry price, a stop price or the size of a position."))
