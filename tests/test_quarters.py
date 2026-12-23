import sqlite3
from pathlib import Path

import pytest

from stock_research.experts import quarters
from stock_research.experts.facts import FactSheet, fill
from stock_research.history.measures import Quarter, measures

DB = Path(__file__).parents[1] / "data/history.sqlite"


def quarter(end, growth, multiple=None):
    return Quarter(end, end, 100.0, growth, 60.0, 30.0, 10.0, 40.0, 30.0, 20.0, 50.0, None,
                   multiple, None)


ROWS = [quarter("2023-10-29", 10.0, 40.0), quarter("2024-01-28", 11.0, 50.0),
        quarter("2024-10-27", 20.0, 30.0), quarter("2025-01-26", 21.0),
        quarter("2025-04-27", 22.0), quarter("2025-07-27", 23.0), quarter("2025-10-26", 30.0, 20.0)]


def made(monkeypatch, peers=None):
    table = {"OWN": ROWS, **(peers or {})}

    def fake(con, ticker, as_of):
        if ticker not in table:
            raise LookupError(ticker)
        return table[ticker]
    monkeypatch.setattr(quarters, "measures", fake)
    sheet = FactSheet("OWN", "2025-12-18", {2025: "2025-01-26"})
    return sheet, quarters.figures(None, sheet, list(peers or {}) + ["GONE"])


def test_the_same_quarter_is_followed_across_years(monkeypatch):
    sheet, gaps = made(monkeypatch)
    assert sheet.facts["S1"].values == {2023: 10.0, 2024: 20.0, 2025: 30.0}
    assert sheet.facts["S4"].values == {2023: 40.0, 2024: 30.0, 2025: 20.0}
    assert fill("{S1@2024} to {S1@2025}", sheet) == "20.0% to 30.0%"
    assert [sheet.facts[f"S{n}"].label[-10:] for n in (5, 8, 11, 14)] == [
        "2025-01-26", "2025-04-27", "2025-07-27", "2025-10-26"]
    assert [sheet.facts[id].values[2025] for id in ("S17", "S18", "S19")] == [35.0, 20.0, 50.0]
    assert gaps == ["同業 GONE 不在歷史資料庫中"]


def test_peers_and_their_middle_figure(monkeypatch):
    peers = {"A": [quarter("2025-09-30", 10.0, 30.0)], "B": [quarter("2025-10-31", 40.0)]}
    sheet, _ = made(monkeypatch, peers)
    assert [sheet.facts[f"K{n}"].values[2025] for n in (1, 2, 3)] == [10.0, 40.0, 25.0]
    assert "B: Revenue growth" in sheet.facts["K2"].label and "K11" not in sheet.facts
    assert sheet.facts["K12"].values == {2025: 30.0}  # only A has a multiple
    assert "## 逐季趨勢與同業最新一季" in quarters.markdown(sheet, [])


def test_a_company_missing_from_the_database_gets_no_quarterly_figures(monkeypatch):
    monkeypatch.setattr(quarters, "measures", lambda *_: (_ for _ in ()).throw(LookupError()))
    sheet = FactSheet("NEW", "2025-12-18", {2025: "2025-01-26"})
    assert quarters.figures(None, sheet, []) == ["NEW 不在歷史資料庫中，未提供逐季趨勢"]
    assert not sheet.facts and quarters.for_model(sheet) == ""


@pytest.mark.skipif(not DB.exists(), reason="the history database is built locally")
@pytest.mark.parametrize("ticker", ["NVDA", "MSFT", "KO"])
def test_figures_match_the_database_output(ticker):
    con = sqlite3.connect(DB)
    rows = measures(con, ticker, "2026-12-18")
    sheet = FactSheet(ticker, "2026-12-18", {2026: ""})
    quarters.figures(con, sheet, [])
    for n, q in enumerate(rows[-4:]):
        for k, key in enumerate(("growth", "gross_margin", "operating_margin")):
            fact = sheet.facts.get(f"S{5 + 3 * n + k}")
            assert (fact.values[int(q.end[:4])] if fact else None) == getattr(q, key)
    for q in quarters.same_quarter(rows):
        assert sheet.facts["S1"].values.get(int(q.end[:4])) == q.growth
