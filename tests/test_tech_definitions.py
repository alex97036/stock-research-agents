import math

from stock_research.tech import definitions as d
from stock_research.tech.annual import merged, yearly


def _fact(start, end, val, filed, form="10-K"):
    row = {"end": end, "val": val, "filed": filed, "form": form, "accn": filed}
    if start:
        row["start"] = start
    return row


def _company(rows: dict[str, list[dict]]) -> dict:
    return {"facts": {"us-gaap": {t: {"units": {"USD": r}} for t, r in rows.items()}}}


def test_yearly_uses_only_ten_k_filed_by_the_day_and_the_latest_restatement():
    company = _company({
        "Revenues": [_fact("2019-01-01", "2019-12-31", 100, "2020-02-01"),
                     _fact("2019-01-01", "2019-12-31", 110, "2021-02-01"),  # restated
                     _fact("2020-01-01", "2020-12-31", 120, "2021-02-01"),
                     _fact("2020-01-01", "2020-03-31", 30, "2020-05-01", "10-Q")],
        "Assets": [_fact(None, "2019-12-31", 500, "2020-02-01")],
    })
    early = yearly(company, "2020-06-30")
    assert list(early) == ["2019-12-31"]
    assert early["2019-12-31"]["revenue"] == 100 and early["2019-12-31"]["assets"] == 500
    late = yearly(company, "2021-06-30")
    assert late["2019-12-31"]["revenue"] == 110 and late["2020-12-31"]["revenue"] == 120


def test_missing_operating_income_and_capital_spending_are_estimated_and_marked():
    company = _company({
        "Revenues": [_fact("2019-01-01", "2019-12-31", 100, "2021-02-01"),
                     _fact("2020-01-01", "2020-12-31", 120, "2021-02-01")],
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesDomestic": [
            _fact("2020-01-01", "2020-12-31", 20, "2021-02-01")],
        "InterestExpense": [_fact("2020-01-01", "2020-12-31", 3, "2021-02-01")],
        "PropertyPlantAndEquipmentNet": [_fact(None, "2019-12-31", 50, "2021-02-01"),
                                         _fact(None, "2020-12-31", 60, "2021-02-01")],
        "DepreciationDepletionAndAmortization": [_fact("2020-01-01", "2020-12-31", 5, "2021-02-01")],
    })
    year = yearly(company, "2021-06-30")["2020-12-31"]
    assert year["operating_income"] == 23
    assert year["capex"] == 15  # 60 - 50 + 5
    assert year["estimated"] == 3


def test_a_successor_replaces_the_same_year_of_its_predecessor():
    old = _company({"Revenues": [_fact("2014-01-01", "2014-12-31", 66, "2015-02-01")]})
    new = _company({"Revenues": [_fact("2014-01-01", "2014-12-31", 67, "2016-02-01"),
                                 _fact("2015-01-01", "2015-12-31", 75, "2016-02-01")]})
    years = merged([old, new], "2016-06-30")
    assert {e: f["revenue"] for e, f in years.items()} == {"2014-12-31": 67, "2015-12-31": 75}


def test_return_on_capital_is_unbounded_when_capital_is_negative_and_profit_positive():
    f = {"assets": 100, "cash": 80, "current_liabilities": 40, "operating_income": 10}
    assert d.invested(f) == -20 and d.roc(f) == math.inf
    assert d.roc({**f, "operating_income": -1}) == -math.inf
    assert d.roc({"assets": 100, "operating_income": 10}) == 0.1


def test_thirds_send_ties_at_a_border_to_the_middle():
    groups = d.thirds({"a": 9, "b": 8, "c": 5, "d": 5, "e": 2, "f": 1})
    assert groups == {"a": "top", "b": "top", "c": "middle", "d": "middle",
                      "e": "bottom", "f": "bottom"}
    groups = d.thirds({"a": 3, "b": 3, "c": 3})
    assert set(groups.values()) == {"middle"}


def test_piotroski_counts_the_nine_signals():
    p = {"net_income": 5, "assets": 100, "operating_cash": 4, "total_debt": 20,
         "current_assets": 50, "current_liabilities": 40, "diluted_shares": 10,
         "revenue": 80, "gross_profit": 30}
    t = {"net_income": 8, "assets": 100, "operating_cash": 12, "total_debt": 10,
         "current_assets": 60, "current_liabilities": 40, "diluted_shares": 10,
         "revenue": 90, "gross_profit": 36}
    assert d.piotroski([p, t]) == 9
    assert d.piotroski([t]) is None


def test_outcome_needs_top_half_and_no_loss_and_marks_companies_gone():
    def years(*roc_and_income):
        return [{"revenue": 100, "assets": 100, "operating_income": r, "net_income": i}
                for r, i in roc_and_income]

    start = {c: (["2015-12-31"], years((10, 5))) for c in "abcd"}
    later = {"a": (["2015-12-31", "2018-12-31", "2020-12-31"], years((10, 5), (5, 1), (40, 20))),
             "b": (["2015-12-31", "2018-12-31", "2020-12-31"], years((10, 5), (5, -1), (30, 9))),
             "c": (["2015-12-31", "2020-12-31"], years((10, 5), (1, 1))),
             "d": (["2015-12-31", "2016-12-31"], years((10, 5), (20, 5)))}
    out = d.outcomes(start, later, "2021-06-30")
    assert out["a"]["R1"] is True
    assert out["b"]["R1"] is False and out["b"]["loss"]  # top half, but lost money
    assert out["c"]["R1"] is False
    assert out["d"] == {"R1": None, "R2": None, "gone": True}
