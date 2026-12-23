import pytest

from stock_research.experts.current import Current, controls_failed, events, latest, price
from stock_research.experts.quality import standards
from tests.test_experts import long_sheet


def quarters():
    """A company whose year ends in January; its third quarter is the latest."""
    spans = {  # revenue, operating income, tax, net income in millions
        ("2025-02-01", "2026-01-31", "10-K", "2026-03-01"): (1000, 200, 40, 160),
        ("2025-02-01", "2025-10-31", "10-Q", "2026-12-01"): (700, 140, 28, 112),
        ("2025-08-01", "2025-10-31", "10-Q", "2026-12-01"): (250, 50, 10, 40),
        ("2026-02-01", "2026-10-31", "10-Q", "2026-12-01"): (1400, 350, 100, 400),
        ("2026-08-01", "2026-10-31", "10-Q", "2026-12-01"): (500, 125, 35, 140),
    }
    tags = ("Revenues", "OperatingIncomeLoss", "IncomeTaxExpenseBenefit", "NetIncomeLoss")
    gaap = {tag: {"units": {"USD": [
        {"start": s, "end": e, "val": 1e6 * values[n], "form": form, "filed": filed}
        for (s, e, form, filed), values in spans.items()]}} for n, tag in enumerate(tags)}
    gaap["LongTermDebtNoncurrent"] = {"units": {"USD": [
        {"end": "2026-10-31", "val": 90e6, "form": "10-Q", "filed": "2026-12-01"}]}}
    return {"facts": {"us-gaap": gaap}}


def test_the_last_four_quarters_are_put_together():
    now = latest(quarters(), "2026-12-18")
    assert now.end == "2026-10-31"
    assert now.year["revenue"] == 1000 + 1400 - 700
    assert now.quarter["revenue"] == 500 and now.quarter_before["revenue"] == 250
    assert now.debt() == 90


def test_a_quarter_filed_after_the_analysis_date_is_not_used():
    now = latest(quarters(), "2026-11-01")
    assert now.end == "2026-01-31" and now.year["revenue"] == 1000


def test_core_earnings_leave_out_gains_on_investments():
    now = latest(quarters(), "2026-12-18")
    rate = (40 + 100 - 28) / (160 + 400 - 112 + 40 + 100 - 28)
    assert now.core(now.year) == pytest.approx((200 + 350 - 140) * (1 - rate))
    assert now.core(now.year) < now.year["net_income"]


def earning(year=100.0, quarter=30.0):
    flat = {"tax": 0.0, "net_income": 1.0}
    return Current("2026-10-31", {"operating_income": year, **flat}, {"operating_income": quarter})


@pytest.mark.parametrize("close, grave, verdict, principle", [
    (250, [], "高估", "not_met"), (220, [], "大致合理", "mixed"), (190, [], "低估", "met"),
    (190, ["延遲申報"], "低於合理價，但折價不足以補償風險", "mixed"),
    (139, ["延遲申報"], "低估", "met")])
def test_more_doubt_asks_for_a_lower_price(close, grave, verdict, principle):
    made = price(earning(), 10, close, {2025: 20, 2026: 20}, grave)
    assert made.fair == (200, 240)
    assert made.verdict() == verdict and made.principle() == principle


def test_a_sharp_fall_in_margin_raises_the_uncertainty():
    assert price(earning(), 10, 190, {2024: 37, 2025: 16, 2026: 54}, []).uncertainty == "中"
    assert price(earning(quarter=-1), 10, 190, {}, []) is None


def test_events_before_the_analysis_date_are_found():
    recent = {"form": ["NT 10-Q", "8-K", "8-K", "8-K"],
              "filingDate": ["2026-12-04", "2026-11-12", "2026-12-20", "2025-01-02"],
              "accessionNumber": ["1-1", "1-2", "1-3", "1-4"], "primaryDocument": ["a"] * 4,
              "items": ["", "5.02,9.01", "4.02", "4.02"]}
    found = events({"cik": "1", "filings": {"recent": recent}}, "2026-12-18")
    assert [(e.filed, e.grave) for e in found] == [("2026-11-12", False), ("2026-12-04", True)]


@pytest.mark.parametrize("words, failed", [
    ("our disclosure controls and procedures (as defined) were not effective to provide", True),
    ("our disclosure controls and procedures were effective at the", False)])
def test_failed_controls_are_read_from_the_report(words, failed):
    assert controls_failed(f"<p>Officers concluded that <b>{words}</b> level.</p>") is failed


def test_standards_tell_good_weak_and_unknown_apart():
    grown = [1000 * 1.15 ** n for n in range(11)]
    good = long_sheet(Revenues=grown, CostOfRevenue=[0.5 * r for r in grown],
                      StockholdersEquity=350)
    now = Current("2026-10-31", {"operating_income": 150, "tax": 0, "net_income": 1},
                  {"revenue": 900}, {"revenue": 800}, {"cash": 10, "debt": 200})
    assert [s.result for s in standards(good, now, [])] == ["符合"] * 5 + ["需由專家判斷"]
    weak = standards(long_sheet(), now, ["延遲申報"])
    assert weak[0].result == "不符合" and weak[5].result == "有疑慮"
    now.balance = {}
    assert standards(good, now, [])[4].result == "資料不足"
