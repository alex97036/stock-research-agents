import json

from stock_research.tech.universe import largest


def _frames(folder, kind, quarter, rows):
    path = folder / kind / f"{quarter}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"data": [{"cik": c, "val": v, "end": e} for c, v, e in rows]}))


def _year(folder, floats, assets):
    quarters = ["CY2014Q4I"] + [f"CY2015Q{q}I" for q in range(1, 5)] + [
        "CY2016Q1I", "CY2016Q2I", "CY2016Q3I"]
    for quarter in quarters:
        _frames(folder, "float", quarter, floats if quarter == "CY2016Q2I" else [])
        _frames(folder, "assets", quarter, assets if quarter == "CY2016Q2I" else [])


def test_size_ranks_tech_companies_and_corrects_or_drops_impossible_floats(tmp_path):
    tech = {1: ("Big", 7372), 2: ("Scaled", 3674), 3: ("Broken", 3674), 4: ("Small", 3571)}
    _year(tmp_path,
          floats=[(1, 500e9, "2016-06-30"), (2, 80e15, "2016-06-30"),
                  (3, 900e9, "2016-06-30"), (4, 5e9, "2016-07-01"), (9, 999e9, "2016-06-30")],
          assets=[(1, 100e9, "2016-06-30"), (2, 40e9, "2016-06-30"), (3, 1e9, "2016-06-30"),
                  (4, 2e9, "2016-06-30"), (9, 100e9, "2016-06-30")])
    rows = largest(2016, tech, tmp_path)
    # 9 is not tech. 3 is 900 times its assets, so it is read as given in thousands and falls
    # to the bottom; a correction can never lift a company up the ranking.
    assert [r["name"] for r in rows] == ["Big", "Scaled", "Small", "Broken"]
    assert rows[1]["float"] == 80e9 and rows[1]["scaled"] == 1_000_000
    assert rows[3]["float"] == 900e6


def test_a_company_no_longer_reporting_drops_out_despite_an_older_float(tmp_path):
    tech = {1: ("Gone", 3674), 2: ("Here", 3674)}
    _year(tmp_path, floats=[(1, 50e9, "2016-06-30"), (2, 10e9, "2016-06-30")],
          assets=[(1, 20e9, "2015-11-01"), (2, 20e9, "2016-06-30")])
    assert [r["name"] for r in largest(2016, tech, tmp_path)] == ["Here"]
