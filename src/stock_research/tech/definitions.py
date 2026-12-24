"""Eight definitions of a good tech company, and what became of each company five years later.

The definitions and hypotheses are fixed in docs/tech-choice.md; the choices made to compute them
from SEC's yearly figures are recorded there too, before any result was seen. No model is used.
"""

from __future__ import annotations

import itertools
import math
from datetime import date, timedelta
from statistics import mean, pstdev

Years = list[dict[str, float]]  # fiscal years known on the day, oldest first
INF = math.inf
_STALE = 550  # days: a latest fiscal year older than this means the company is gone


def _div(a: float | None, b: float | None) -> float | None:
    if a is None or b is None or b <= 0:
        return None
    return a / b


def _cash(f: dict) -> float:
    return f.get("cash", 0.0) + f.get("short_investments", 0.0)


def invested(f: dict) -> float | None:
    """Operating capital: assets less cash and less current liabilities that bear no interest."""
    if "assets" not in f:
        return None
    owed = f.get("current_liabilities", 0.0) - f.get("debt_soon", 0.0) - f.get("short_debt", 0.0)
    return f["assets"] - _cash(f) - max(owed, 0.0)


def _return(income: float | None, capital: float | None) -> float | None:
    """Income over capital; capital at or below nought earns an unbounded return if income is positive."""
    if income is None or capital is None:
        return None
    if capital <= 0:
        return INF if income > 0 else -INF
    return income / capital


def roc(f: dict) -> float | None:
    """Return on capital, the measure of R1: operating income over operating capital."""
    return _return(f.get("operating_income"), invested(f))


def _margin(f: dict) -> float | None:
    """Gross margin, or operating margin where the company reports no cost of revenue."""
    profit = f.get("gross_profit", f.get("operating_income"))
    return _div(profit, f.get("revenue"))


def _fcf(f: dict) -> float | None:
    if "operating_cash" not in f or "capex" not in f:
        return None
    return f["operating_cash"] - f["capex"]


# --- D1: the project's six standards, on yearly figures -------------------------------------


def _growth(first: float, last: float, years: int) -> float | None:
    if years <= 0 or first <= 0 or last <= 0:
        return None
    return (last / first) ** (1 / years) - 1


def six_standards(h: Years) -> dict[str, bool]:
    """The five standards a program can judge; the sixth needs an expert."""
    last, ten = h[-1], h[-10:]
    met = {}
    g = _growth(ten[0]["revenue"], last["revenue"], len(ten) - 1) if len(ten) >= 4 else None
    met["growth"] = (g is not None and g >= 0.10 and len(h) >= 2
                     and last["revenue"] > h[-2]["revenue"])
    margins = [_margin(f) for f in ten]
    met["margin"] = (len(ten) >= 4 and None not in margins
                     and mean(margins[-3:]) >= mean(margins[:3]) - 0.01)
    roes = [_div(f.get("net_income"), f.get("equity")) for f in ten]
    met["equity"] = (len(ten) >= 3 and None not in roes
                     and mean(roes) > 0.20 and min(roes) >= 0.15)
    free = [_fcf(f) for f in ten]
    income = [f.get("net_income") for f in ten]
    met["cash"] = (len(ten) >= 3 and None not in free and None not in income
                   and min(free) > 0 and sum(free) >= 0.7 * sum(income))
    core = sum(f.get("operating_income", 0.0) - f.get("interest", 0.0) - f.get("tax", 0.0)
               for f in h[-3:])
    met["safety"] = (last.get("cash", 0.0) >= last["total_debt"]
                     or last["total_debt"] < 3 * core)
    return met


# --- feature sets for the other definitions ----------------------------------------------------


def _per_year(now: float | None, then: float | None, base: float | None, k: int) -> float | None:
    change = None if now is None or then is None else _div(now - then, base)
    return None if change is None else change / k


def _back(h: Years, most: int) -> int:
    return min(most, len(h) - 1)


def features(h: Years, market_value: float) -> dict[str, dict[str, float | None]]:
    """Inputs of D2 to D8, each with the direction in which it is better (see ``BETTER``)."""
    t = h[-1]
    a = t.get("assets")
    k = _back(h, 5)
    old = h[-1 - k] if k >= 2 else None
    p = h[-2] if len(h) >= 2 else None
    five = h[-5:]

    def grow(item: str, base: str) -> float | None:
        if old is None or item not in t or item not in old:
            return None
        change = _div(t[item] - old[item], old.get(base))
        return None if change is None else change / k

    roes = [_div(f.get("net_income"), f.get("equity")) for f in five]
    debt = t["total_debt"]
    z = None
    if a and {"current_assets", "current_liabilities", "liabilities", "operating_income"} <= t.keys():
        z = (1.2 * (t["current_assets"] - t["current_liabilities"]) / a
             + 1.4 * t.get("retained", 0.0) / a + 3.3 * t["operating_income"] / a
             + 0.6 * (_div(market_value, t["liabilities"]) or 0.0) + t["revenue"] / a)
    paid = sum(f.get("dividends", 0.0) + f.get("buybacks", 0.0) for f in five)
    earned = sum(f.get("net_income", 0.0) for f in five)

    qmj = {
        "profit": {"gpoa": _div(t.get("gross_profit"), a), "roe": roes[-1],
                   "roa": _div(t.get("net_income"), a), "cfoa": _div(_fcf(t), a),
                   "gmar": _div(t.get("gross_profit"), t["revenue"]),
                   "acc": _div(t.get("operating_cash", 0) - t.get("net_income", 0), a)
                   if {"operating_cash", "net_income"} <= t.keys() else None},
        "growth": {"gpoa": grow("gross_profit", "assets"), "roe": grow("net_income", "equity"),
                   "roa": grow("net_income", "assets"),
                   "cfoa": _per_year(_fcf(t), None if old is None else _fcf(old),
                                     None if old is None else old.get("assets"), k),
                   "gmar": grow("gross_profit", "revenue")},
        "safety": {"lev": _div(debt, a),
                   "roe_vol": pstdev(roes) if len(roes) >= 3 and None not in roes else None,
                   "z": z},
        "payout": {"eiss": (_div(t.get("diluted_shares"), p.get("diluted_shares")) - 1
                            if p and _div(t.get("diluted_shares"), p.get("diluted_shares")) else None),
                   "diss": (_div(debt - p["total_debt"], p.get("assets")) if p else None),
                   "npop": _div(paid, earned) if earned > 0 else None},
    }

    capital = invested(t)
    nwc = None
    if {"current_assets", "current_liabilities"} <= t.keys():
        nwc = (t["current_assets"] - _cash(t)) - (t["current_liabilities"]
                                                   - t.get("debt_soon", 0.0) - t.get("short_debt", 0.0))
    ebit = t.get("operating_income")
    owner = [_div(f.get("net_income", 0) + f.get("depreciation", 0) - f.get("capex", 0),
                  f.get("assets")) if "capex" in f and "net_income" in f else None for f in five]
    rises = [b["revenue"] > a_["revenue"] for a_, b in itertools.pairwise(five)]

    rnd = [f.get("rnd", 0.0) for f in h[-6:]]  # this year and up to five before
    stock = rnd[::-1]  # this year first
    rd_capital = sum(x * (1 - i / 5) for i, x in enumerate(stock[:5]))
    rd_amort = sum(x / 5 for x in stock[1:6])
    adjusted = None
    if ebit is not None and capital is not None:
        adjusted = _return(ebit + stock[0] - rd_amort, capital + rd_capital)
    after_pay = _fcf(t)

    return {
        "qmj": qmj,
        "gp_assets": {"gp_assets": _div(t.get("gross_profit"), a)},
        "magic": {"roc": _return(ebit, None if nwc is None else nwc + t.get("ppe", 0.0)),
                  "yield": _return(ebit, market_value + debt - _cash(t))},
        "bowen": {"owner": owner[-1],
                  "owner_vol": (pstdev(owner) if len(owner) >= 3 and None not in owner
                                else None),
                  "persist": mean(rises) if len(rises) >= 2 else None,
                  "lev": _div(debt, a)},
        "tech": {"adj_roic": adjusted,
                 "fcf_less_pay": _div(None if after_pay is None
                                      else after_pay - t.get("stock_pay", 0.0), a)},
        "growth": {"revenue": (_growth(h[-1 - _back(h, 3)]["revenue"], t["revenue"], _back(h, 3))
                               if _back(h, 3) >= 2 else None)},
    }


# Inputs where less is better; every other input is better when larger.
LOWER = {"lev", "roe_vol", "eiss", "diss", "owner_vol"}


def _ranks(values: dict[str, float | None], lower: bool) -> dict[str, float]:
    """Standardised average ranks (ties share a rank); larger is better."""
    known = {k: v for k, v in values.items() if v is not None and not math.isnan(v)}
    if len(known) < 3:
        return {}
    order = sorted(known, key=lambda k: known[k], reverse=lower)
    rank: dict[str, float] = {}
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and known[order[j + 1]] == known[order[i]]:
            j += 1
        for k in order[i:j + 1]:
            rank[k] = (i + j) / 2
        i = j + 1
    mid, spread = mean(rank.values()), pstdev(rank.values()) or 1.0
    return {k: (r - mid) / spread for k, r in rank.items()}


def _combine(per_input: list[dict[str, float]], names: list[str]) -> dict[str, float]:
    out = {}
    for name in names:
        got = [scores[name] for scores in per_input if name in scores]
        if got:
            out[name] = mean(got)
    return out


def _score(rows: dict[str, dict[str, float | None]]) -> dict[str, float]:
    """Mean of the standardised ranks of a definition's inputs, across one year's companies."""
    inputs = {i for row in rows.values() for i in row}
    return _combine([_ranks({c: row.get(i) for c, row in rows.items()}, i in LOWER)
                     for i in sorted(inputs)], list(rows))


DEFINITIONS = ("D1", "D2", "D3", "D4", "D5", "D6", "D7", "D8")


def piotroski(h: Years) -> int | None:
    if len(h) < 2:
        return None
    t, p = h[-1], h[-2]

    def ratio(f: dict, a: str, b: str) -> float | None:
        return _div(f.get(a), f.get(b))

    def lev(f: dict) -> float | None:
        return _div(f["total_debt"], f.get("assets"))

    roa_t, roa_p = ratio(t, "net_income", "assets"), ratio(p, "net_income", "assets")
    cur_t, cur_p = ratio(t, "current_assets", "current_liabilities"), ratio(
        p, "current_assets", "current_liabilities")
    lev_t, lev_p = lev(t), lev(p)
    signals = [
        roa_t is not None and roa_t > 0,
        t.get("operating_cash", 0) > 0,
        None not in (roa_t, roa_p) and roa_t > roa_p,
        {"operating_cash", "net_income"} <= t.keys() and t["operating_cash"] > t["net_income"],
        None not in (lev_t, lev_p) and (lev_t < lev_p or lev_t == lev_p == 0),
        None not in (cur_t, cur_p) and cur_t > cur_p,
        {"diluted_shares"} <= t.keys() & p.keys() and t["diluted_shares"] <= p["diluted_shares"],
        None not in (_margin(t), _margin(p)) and _margin(t) > _margin(p),
        None not in (ratio(t, "revenue", "assets"), ratio(p, "revenue", "assets"))
        and ratio(t, "revenue", "assets") > ratio(p, "revenue", "assets"),
    ]
    return sum(bool(s) for s in signals)


def scores(cohort: dict[str, tuple[Years, float]]) -> dict[str, dict[str, float]]:
    """Definition -> company -> score for one year's companies, given (years, market value)."""
    feats = {c: features(h, mv) for c, (h, mv) in cohort.items()}
    out: dict[str, dict[str, float]] = {}
    out["D1"] = {c: float(sum(six_standards(h).values())) for c, (h, _) in cohort.items()}
    parts = [_score({c: f["qmj"][part] for c, f in feats.items()})
             for part in ("profit", "growth", "safety", "payout")]
    out["D2"] = _combine(parts, list(cohort))
    for name, key in (("D3", "gp_assets"), ("D5", "magic"), ("D6", "bowen"), ("D7", "tech"),
                      ("D8", "growth")):
        out[name] = _score({c: f[key] for c, f in feats.items()})
    out["D4"] = {c: float(s) for c, (h, _) in cohort.items() if (s := piotroski(h)) is not None}
    return out


def thirds(score: dict[str, float]) -> dict[str, str]:
    """Top, middle or bottom third by average rank; ties at a border go to the middle."""
    n = len(score)
    ranked = _ranks(score, lower=False) if n >= 3 else {}
    if not ranked:
        return {}
    order = sorted(ranked, key=lambda c: -ranked[c])
    position: dict[str, float] = {}
    i = 0
    while i < n:
        j = i
        while j + 1 < n and ranked[order[j + 1]] == ranked[order[i]]:
            j += 1
        for c in order[i:j + 1]:
            position[c] = (i + j) / 2 + 1  # 1 is best
        i = j + 1
    return {c: "top" if pos <= n / 3 else "bottom" if pos > 2 * n / 3 else "middle"
            for c, pos in position.items()}


# --- outcomes -------------------------------------------------------------------------------


def alive(h: Years, ends: list[str], as_of: str) -> bool:
    return bool(ends) and date.fromisoformat(ends[-1]) >= date.fromisoformat(as_of) - timedelta(_STALE)


def outcomes(start: dict[str, tuple[list[str], Years]],
             later: dict[str, tuple[list[str], Years]],
             as_of_later: str) -> dict[str, dict]:
    """R1 and R2 for one year's companies.

    ``start`` and ``later`` give each company's fiscal year ends and figures on the starting
    day and five years on. R1 is None for a company gone by then (acquired or delisted).
    """
    living = {c for c, (ends, h) in later.items() if alive(h, ends, as_of_later)}
    later_roc = {c: roc(later[c][1][-1]) for c in living}
    known = {c: v for c, v in later_roc.items() if v is not None}
    order = sorted(known, key=lambda c: -known[c])
    upper = set(order[:len(order) // 2])
    out = {}
    for c, (ends, h) in start.items():
        if c not in living or c not in known:
            out[c] = {"R1": None, "R2": None, "gone": c not in living}
            continue
        later_ends, later_h = later[c]
        between = [f for e, f in zip(later_ends, later_h) if e > ends[-1]]
        losses = any(f.get("net_income", 0) < 0 for f in between)
        r2 = (later_h[-1]["revenue"] / h[-1]["revenue"] - 1) if h[-1]["revenue"] > 0 else None
        out[c] = {"R1": c in upper and not losses, "R2": r2, "gone": False,
                  "loss": losses, "upper": c in upper}
    return out
