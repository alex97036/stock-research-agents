import json
import sqlite3

from stock_research.berkshire.actions import Event, events, summary
from stock_research.berkshire.actions import tests as hypotheses
from stock_research.berkshire.thirteenf import holdings, positions, read_table

TABLE = """<informationTable xmlns="http://www.sec.gov/edgar/document/thirteenf/informationtable">
<infoTable><nameOfIssuer>APPLE INC</nameOfIssuer><titleOfClass>COM</titleOfClass>
<cusip>037833100</cusip><value>{value}</value><shrsOrPrnAmt><sshPrnamt>{shares}</sshPrnamt>
</shrsOrPrnAmt></infoTable></informationTable>"""


def folder(tmp_path, filings, kinds=None):
    (tmp_path / "13f").mkdir()
    listed = []
    for n, (form, filed, period, value, shares) in enumerate(filings):
        (tmp_path / "13f" / f"a{n}.xml").write_text(TABLE.format(value=value, shares=shares))
        listed.append([form, filed, f"a{n}", period])
    (tmp_path / "13f-list.json").write_text(json.dumps(listed))
    (tmp_path / "amendments.json").write_text(json.dumps(kinds or {}))
    return tmp_path


def test_values_in_thousands_before_2023_and_a_restatement_replaces(tmp_path):
    made = holdings(folder(tmp_path, [
        ("13F-HR", "2022-11-14", "2022-09-30", 5, 10),
        ("13F-HR", "2023-11-14", "2023-09-30", 5000, 10),
        ("13F-HR/A", "2023-11-16", "2023-09-30", 6000, 12)], {"a2": "RESTATEMENT"}))
    assert made["2022-09-30"]["037833100"]["value"] == 5000
    assert made["2023-09-30"]["037833100"]["shares"] == 12  # not 22
    assert read_table(TABLE.format(value=1, shares=2).encode())[0]["issuer"] == "APPLE INC"


def test_amendments_with_new_holdings_are_added(tmp_path):
    made = holdings(folder(tmp_path, [("13F-HR", "2020-11-16", "2020-09-30", 1, 10),
                                      ("13F-HR/A", "2021-02-16", "2020-09-30", 1, 5)],
                           {"a1": "NEW HOLDINGS"}))
    assert made["2020-09-30"]["037833100"]["shares"] == 15
    assert positions(made, {"APPLE INC": ["AAPL"]})["AAPL"]["2020-09-30"]["shares"] == 15


def splits_db(rows=()):
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE splits (ticker TEXT, day TEXT, ratio REAL)")
    con.executemany("INSERT INTO splits VALUES (?, ?, ?)", rows)
    return con


def test_events_merge_quarters_and_ignore_splits():
    ends = ["2020-03-31", "2020-06-30", "2020-09-30", "2020-12-31", "2021-03-31"]
    held = {"AAPL": {"2020-03-31": {"shares": 100, "value": 1}, "2020-06-30": {"shares": 105, "value": 1},
                     "2020-09-30": {"shares": 420, "value": 1},  # a four-for-one split
                     "2020-12-31": {"shares": 600, "value": 2}, "2021-03-31": {"shares": 900, "value": 3}}}
    made = events(held, ends, splits_db([("AAPL", "2020-08-31", 4.0)]), {})
    kinds = [(e.kind, e.end, e.quarters) for e in made]
    assert kinds == [("hold", "2020-06-30", 1), ("hold", "2020-09-30", 1), ("buy", "2020-12-31", 2)]


def test_a_sale_that_empties_keeps_the_value_before():
    held = {"X": {"2020-03-31": {"shares": 10, "value": 5e9}}}
    made = events(held, ["2020-03-31", "2020-06-30"], splits_db(), {"X": {"2020-06-30": "merger"}})
    assert (made[0].kind, made[0].value, made[0].special) == ("sell", 5e9, "merger")


def test_hypotheses_are_unknown_without_figures_and_specials_are_left_out():
    from stock_research.berkshire.actions import Seen
    s = Seen(10.0, 8.0, "core", 12.0, 25.0, -30.0, 20.0, 21.0, -5.0, 1.0, None)
    t = hypotheses(s)
    assert t["B1"] and t["B2"] and t["B3"] and t["S1"] and not t["S3"] and t["B5"] is None
    rows = [{"kind": "buy", "end": "2016-03-31", "special": "", "tests": t},
            {"kind": "buy", "end": "2016-03-31", "special": "merger", "tests": t},
            {"kind": "buy", "end": "2026-03-31", "special": "", "tests": t}]
    assert summary(rows)["B1"]["buy"] == (1, 1)
    assert Event("X", "buy", "e", "s", None, 1.0).quarters == 1


def test_the_filing_before_a_decision_and_its_8k_items():
    from stock_research.berkshire.filings import before
    rows = [{"form": "10-K", "filed": "2020-02-01", "items": ""},
            {"form": "10-Q", "filed": "2020-05-01", "items": ""},
            {"form": "10-Q", "filed": "2020-08-01", "items": ""},  # after the quarter ends
            {"form": "8-K", "filed": "2020-04-01", "items": "5.02,9.01"},
            {"form": "8-K", "filed": "2019-06-01", "items": "2.05"}]  # too early
    found = before(rows, "2020-06-30")
    assert found["report"]["filed"] == "2020-05-01"
    assert found["items"] == {"5.02": 1, "9.01": 1}


def test_every_decision_gets_the_same_eight_questions():
    from stock_research.berkshire.reading import QUESTIONS, questions, report_kind
    assert len(QUESTIONS) == 8 and [q["id"] for q in questions()][-1] == "R8"
    assert (report_kind("10-Q"), report_kind("10-K")) == ("quarterly", "annual")


def test_blind_cases_leave_out_what_formed_the_rules_and_are_drawn_the_same_each_time():
    from stock_research.berkshire.blind import choose, pool

    def event(ticker, kind, end, value=2e9, special=""):
        return {"ticker": ticker, "kind": kind, "end": end, "start": end, "value": value,
                "special": special}
    events = [event("AAA", "buy", "2016-03-31"), event("AAA", "hold", "2016-06-30"),  # too near
              event("AAA", "hold", "2018-03-31"), event("BBB", "sell", "2021-03-31"),
              event("MSFT", "buy", "2016-03-31"), event("READ", "sell", "2016-03-31"),
              event("CCC", "hold", "2022-03-31", value=5e8),  # too small
              event("DDD", "buy", "2026-03-31"), event("EEE", "buy", "2017-03-31", special="x")]
    left = {(e["ticker"], e["kind"], e["end"]) for e in pool(events, {"READ"})}
    assert left == {("AAA", "buy", "2016-03-31"), ("AAA", "hold", "2018-03-31"),
                    ("BBB", "sell", "2021-03-31")}
    first = choose(events, {"READ"}, lambda t, d: True)
    assert first == choose(events, {"READ"}, lambda t, d: True)
    assert [c["ticker"] for c in choose(events, {"READ"}, lambda t, d: t != "AAA")] == ["BBB"]
