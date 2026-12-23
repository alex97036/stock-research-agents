import pytest

from stock_research.history.measures import markdown, measures
from stock_research.history.store import as_known, connect, save_company, save_prices

YEAR = "2025-01-01"
ENDS = ("2025-03-31", "2025-06-30", "2025-09-30", "2025-12-31")
STARTS = ("2025-01-01", "2025-04-01", "2025-07-01", "2025-10-01")
FILED = ("2025-05-01", "2025-08-01", "2025-11-01", "2026-02-15")


def row(start, end, value, filed, form="10-Q"):
    made = {"end": end, "val": value, "filed": filed, "form": form, "accn": f"{filed}-{form}"}
    return made | ({"start": start} if start else {})


def year(*quarters):
    """Three quarters by themselves, then the whole year, as companies file them."""
    rows = [row(STARTS[n], ENDS[n], quarters[n] * 1e6, FILED[n]) for n in range(3)]
    rows += [row(YEAR, ENDS[n], sum(quarters[:n + 1]) * 1e6, FILED[n]) for n in (1, 2)]
    return [*rows, row(YEAR, ENDS[3], sum(quarters) * 1e6, FILED[3], "10-K")]


def saved(shares=None, **items):
    con = connect(":memory:")
    gaap = {tag: {"units": {"USD": rows}} for tag, rows in items.items()}
    if shares:
        gaap["WeightedAverageNumberOfDilutedSharesOutstanding"] = {"units": {"shares": shares}}
    save_company(con, "X", 1, {"entityName": "X Corp", "facts": {"us-gaap": gaap}})
    return con


def values(con, item, as_of="2030-01-01"):
    return {end: value / 1e6 for end, value in as_known(con, "X", as_of).get(item, {}).items()}


def test_the_fourth_quarter_is_the_year_less_nine_months():
    con = saved(NetIncomeLoss=year(10, 20, 30, 45))
    assert values(con, "net_income") == dict(zip(ENDS, (10, 20, 30, 45), strict=True))
    how = dict(con.execute("SELECT end, how FROM quarters WHERE item = 'net_income'"))
    assert how[ENDS[2]] == "reported" and how[ENDS[3]] == "difference"


def test_later_filings_and_corrections_are_not_seen_early():
    rows = [*year(10, 20, 30, 45), row(STARTS[0], ENDS[0], 8e6, "2026-05-01")]
    con = saved(NetIncomeLoss=rows)
    assert values(con, "net_income", "2025-08-01") == {ENDS[0]: 10, ENDS[1]: 20}
    assert values(con, "net_income", "2026-04-30")[ENDS[0]] == 10
    assert values(con, "net_income", "2026-05-01")[ENDS[0]] == 8


def test_a_corrected_year_is_not_mixed_with_uncorrected_months():
    con = saved(NetIncomeLoss=[*year(10, 20, 30, 45),
                               row(YEAR, ENDS[3], 205e6, "2027-02-15", "10-K")])
    assert values(con, "net_income")[ENDS[3]] == 45


def test_a_quarter_in_a_yearly_report_does_not_replace_a_quarterly_one():
    wrong = [row(STARTS[0], ENDS[0], 99e6, "2026-02-15", "10-K"),
             row(STARTS[3], ENDS[3], 105e6, "2027-02-15", "10-K")]  # the year, dated as a quarter
    con = saved(NetIncomeLoss=year(10, 20, 30, 45) + wrong)
    assert values(con, "net_income")[ENDS[0]] == 10
    assert values(con, "net_income")[ENDS[3]] == 45


def test_an_older_name_fills_only_what_the_newer_one_lacks():
    con = saved(NetIncomeLoss=year(1, 1, 1, 1), SalesRevenueNet=year(100, 100, 100, 100),
                Revenues=[row(STARTS[2], ENDS[2], 120e6, FILED[2])])
    assert values(con, "revenue") == {ENDS[0]: 100, ENDS[1]: 100, ENDS[2]: 120, ENDS[3]: 100}


def test_interest_named_differently_in_the_yearly_report_is_still_subtracted():
    months = [r for r in year(10, 10, 10, 10) if r["form"] == "10-Q"]
    whole = row(YEAR, ENDS[3], 41e6, FILED[3], "10-K")
    con = saved(NetIncomeLoss=year(1, 1, 1, 1), InterestExpense=months,
                InterestExpenseNonoperating=[whole])
    assert values(con, "interest")[ENDS[3]] == pytest.approx(11)
    con = saved(NetIncomeLoss=year(1, 1, 1, 1), InterestExpense=months,
                InterestExpenseNonoperating=[whole | {"val": 90e6}])
    assert ENDS[3] not in values(con, "interest")


def test_a_flipped_tax_needs_both_another_filing_and_the_income_to_agree():
    before = ("IncomeLossFromContinuingOperationsBeforeIncomeTaxes"
              "ExtraordinaryItemsNoncontrollingInterest")
    income = {"NetIncomeLoss": year(80, 80, 80, 80), before: year(100, 100, 100, 100)}
    good = year(20, 20, 20, 20)
    flipped = [r | {"val": -r["val"]} if r["form"] == "10-K" else r for r in good]
    again = row(YEAR, ENDS[3], 80e6, "2027-02-15", "10-K")
    con = saved(**income, IncomeTaxExpenseBenefit=[*flipped, again])
    assert values(con, "tax", "2026-03-01")[ENDS[3]] == 20
    assert con.execute("SELECT DISTINCT why FROM corrections").fetchall() == [("sign",)]
    con = saved(**income, IncomeTaxExpenseBenefit=flipped)
    assert values(con, "tax")[ENDS[3]] == -140  # no second filing: left as it was filed


def test_shares_given_in_thousands_are_put_right():
    rows = [row(s, e, 5e8, f) for s, e, f in zip(STARTS, ENDS, FILED, strict=True)]
    con = saved([*rows, row(YEAR, ENDS[3], 5e5, "2026-02-16", "10-K")],
                NetIncomeLoss=year(1, 1, 1, 1))
    assert con.execute("SELECT min(value) FROM reported WHERE item = 'diluted_shares'"
                       ).fetchone() == (5e8,)


def test_price_multiples_use_prices_and_shares_of_the_day_across_a_split():
    shares = [row(s, e, 1e6, f) for s, e, f in zip(STARTS, ENDS, FILED, strict=True)]
    con = saved(shares, NetIncomeLoss=year(10, 10, 10, 10), Revenues=year(100, 100, 100, 110))
    # Two for one on the first trading day after the report: 800 a share became 400.
    save_prices(con, "X", [["2026-02-13", 800], ["2026-02-17", 400], ["2027-02-18", 300]],
                [["2026-02-17", 2.0]])
    last = measures(con, "X", "2027-03-01")[-1]
    assert last.price == 400 and last.earnings_multiple == pytest.approx(20)
    assert last.price_after_year == pytest.approx(-25)
    assert measures(con, "X", "2026-12-31")[-1].price_after_year is None
    assert "| 2025-12-31 | 2026-02-15 |" in markdown("X", "2027-03-01", [last])


def test_a_quarter_first_seen_a_year_late_has_no_price():
    con = saved(NetIncomeLoss=[row(STARTS[0], ENDS[0], 1e6, "2026-05-01")])
    save_prices(con, "X", [["2026-05-04", 10]], [])
    assert measures(con, "X", "2026-06-01")[0].price is None


def test_a_company_without_us_gaap_figures_is_refused():
    with pytest.raises(ValueError, match="US-GAAP"):
        save_company(connect(":memory:"), "TSM", 1, {"facts": {"ifrs-full": {}}})
