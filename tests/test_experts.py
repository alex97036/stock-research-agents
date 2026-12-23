import pytest

from stock_research.experts import buffett, engine
from stock_research.experts.checks import check_answer, check_text, loose_numbers
from stock_research.experts.compare import comparisons, verdicts
from stock_research.experts.facts import add_context, build, confirm, fill
from stock_research.experts.panel import explain_margin
from stock_research.experts.report import to_markdown
from stock_research.experts.valuation import growth_needed, how_often, value, worth
from stock_research.rag.index import Passage


def row(end, val, filed, start=None, form="10-K"):
    return {"end": end, "val": val, "filed": filed, "form": form} | (
        {"start": start} if start else {})


def company():
    def flow(*values, filed="2026-03-01"):
        return {"units": {"USD": [row(f"{y}-01-31", v, filed, f"{y - 1}-02-01")
                                  for y, v in zip((2024, 2025, 2026), values, strict=True)]}}
    gaap = {
        "Revenues": flow(800e6, 900e6, 1000e6), "CostOfRevenue": flow(400e6, 450e6, 600e6),
        "NetIncomeLoss": flow(80e6, 90e6, 100e6), "OperatingIncomeLoss": flow(90e6, 95e6, 120e6),
        "NetCashProvidedByUsedInOperatingActivities": flow(100e6, 110e6, 150e6),
        "PaymentsToAcquirePropertyPlantAndEquipment": flow(50e6, 60e6, 90e6),
        "DepreciationDepletionAndAmortization": flow(20e6, 25e6, 30e6),
        "StockholdersEquity": {"units": {"USD": [
            row("2025-01-31", 400e6, "2026-03-01"), row("2026-01-31", 600e6, "2026-03-01")]}},
        "WeightedAverageNumberOfDilutedSharesOutstanding": {"units": {"shares": [
            row("2024-01-31", 10e6, "2024-03-01", "2023-02-01"),  # before a 3-for-1 split
            row("2025-01-31", 30e6, "2026-03-01", "2024-02-01"),
            row("2026-01-31", 29e6, "2026-03-01", "2025-02-01")]}},
    }
    cover = [row("2026-02-28", 28e6, "2026-03-01"), row("2027-02-28", 20e6, "2027-03-01")]
    return {"facts": {"us-gaap": gaap,
                      "dei": {"EntityCommonStockSharesOutstanding": {"units": {"shares": cover}}}}}


def sheet():
    return build(company(), "TEST", "2026-12-18", 50.0)


def test_ratios_are_worked_out_from_reported_figures():
    facts = sheet().facts
    assert facts["C1"].values[2026] == pytest.approx(40)
    assert facts["C3"].values == {2026: pytest.approx(20)}  # needs the equity of both year ends
    assert facts["C6"].values[2026] == pytest.approx(100 + 30 - 90)
    assert facts["M2"].values[2026] == pytest.approx(50 * 28)  # the later share count is unseen
    assert facts["M3"].values[2026] == pytest.approx(14)


def test_figures_filed_after_the_analysis_date_are_ignored():
    data = company()
    data["facts"]["us-gaap"]["NetIncomeLoss"]["units"]["USD"].append(
        row("2026-01-31", 1e6, "2027-03-01", "2025-02-01"))
    assert build(data, "TEST", "2026-12-18", 50.0).facts["N3"].values[2026] == 100


def test_quarters_are_not_taken_for_years():
    data = company()
    data["facts"]["us-gaap"]["Revenues"]["units"]["USD"].append(
        row("2026-01-31", 300e6, "2026-03-01", "2025-11-01"))
    assert build(data, "TEST", "2026-12-18", 50.0).facts["N1"].values[2026] == 1000


def test_share_counts_from_before_a_split_are_left_out():
    assert sorted(sheet().facts["N13"].values) == [2025, 2026]


def test_figures_are_filled_in_and_unknown_ones_stay_visible():
    assert fill("營收 {N1@2026}，毛利率 {C1@2026}，{N1@1999}", sheet()) == (
        "營收 10.0 億美元，毛利率 40.0%，{N1@1999}")


def test_numbers_written_by_hand_are_caught():
    assert loose_numbers("2026 年 10-K 顯示 {N1@2026}，共 5,200 家，約 7%", ["5,200 stores"]) == ["7"]


PASSAGE = {"P1": "We operate 5,200\nstores.  Competition is intense."}


def answer(**change):
    return {"id": "Q1", "answer": "yes", "finding": "共有 5,200 家門市。",
            "quotes": [{"passage": "P1", "quote": "We operate 5,200 stores."}]} | change


@pytest.mark.parametrize("change, problems", [
    ({}, 0),
    ({"quotes": [{"passage": "P1", "quote": "We operate 5,300 stores."}]}, 2),
    ({"quotes": [{"passage": "P9", "quote": "Competition is intense."}],
      "finding": "競爭激烈。"}, 1),
    ({"quotes": [], "finding": "有。"}, 1),
    ({"quotes": [], "finding": "未說明。", "answer": "not_stated"}, 0),
    ({"quotes": [{"passage": "P1", "quote": " "}], "finding": "有。"}, 1),
])
def test_answers_must_quote_the_passages_they_were_given(change, problems):
    assert len(check_answer(answer(**change), PASSAGE)) == problems


def passage():
    return Passage(1, "TEST", "10-K", "0001", "2026-03-01", "2026-01-31", "https://example.test",
                   "1", "Stores", 3, 3, PASSAGE["P1"])


def question(id):
    return {"id": id, "principle": "durable_advantage", "question": "?", "why": ""}


def test_a_question_with_no_passages_is_not_sent_to_the_model():
    sent = []

    def ask(system, prompt, schema):
        sent.append(prompt)
        return {"answers": [answer()]}
    answers, _ = buffett.EXPERT.answer_questions(ask, [question("Q1"), question("Q2")],
                                          {"Q1": [passage()], "Q2": []})
    assert len(sent) == 1 and "Q2" not in sent[0]
    assert [a["answer"] for a in answers] == ["yes", "not_stated"]
    assert answers[0]["quotes"][0]["page"] == 3


def test_a_bad_quotation_is_sent_back_once_and_then_marked():
    sent = []

    def ask(system, prompt, schema):
        sent.append(prompt)
        return {"answers": [answer(quotes=[{"passage": "P1", "quote": "Made up, 5,200."}])]}
    answers, rounds = buffett.EXPERT.answer_questions(ask, [question("Q1")], {"Q1": [passage()]})
    assert rounds == len(sent) == 2 and "Made up" in sent[1]
    assert answers[0]["check"] == "failed"


def opinion(**change):
    return {"stance": "neutral", "confidence": "low", "confidence_reason": "缺少估值。",
            "horizon": "over_3_years", "plain_summary": "獲利穩定，但價格無法判斷。",
            "principles": [{"principle": p.id, "verdict": "unclear", "text": "證據不足。",
                            "answer_ids": []} for p in buffett.PRINCIPLES],
            "reasons": [{"kind": "fact", "text": "毛利率為 {C1@2026}。", "answer_ids": []}],
            "key_assumption": "毛利率維持。",
            "falsifiers": [{"metric": "毛利率", "condition": "連續下降", "check_when": "下一份年報"}],
            "missing_data": [],
            "problems": [{"kind": "temporary", "text": "毛利率為 {C1@2026}，受一次性費用影響。",
                          "answer_ids": []}]} | change


@pytest.mark.parametrize("change, word", [
    ({}, None),
    ({"stance": "favorable"}, "margin_of_safety"),
    ({"reasons": [{"kind": "fact", "text": "毛利率為 40%。", "answer_ids": []}]}, "40"),
    ({"key_assumption": "收購付款為 {Q12@2026}。"}, "braces"),
    ({"reasons": [{"kind": "fact", "text": "門市很多。", "answer_ids": ["Q1"]}]}, "Q1"),
    ({"principles": []}, "exactly once"),
    ({"falsifiers": []}, "falsifier"),
    ({"problems": []}, "sort at least one"),
    ({"problems": [{"kind": "business_decline", "text": "競爭加劇。", "answer_ids": []}]},
     "problems 1: cites no evidence"),
])
def test_opinions_are_checked(change, word):
    failed = [{**answer(), "check": "failed"}]
    problems = buffett.EXPERT.check_opinion(opinion(**change), sheet(), failed)
    assert (not problems) if word is None else any(word in p for p in problems)


def test_core_questions_come_first_and_name_the_fiscal_year():
    def ask(system, prompt, schema):
        return {"questions": [{"principle": "management", "question": "Extra?", "why": ""}]}
    questions = buffett.EXPERT.plan_questions(ask, sheet())
    assert len(questions) == len(buffett.CORE) + 1
    assert [q["id"] for q in questions][-1] == f"Q{len(questions)}" and not questions[-1]["core"]
    assert "fiscal 2026" in questions[0]["question"]
    assert not any("{" in q["question"] for q in questions)


@pytest.mark.parametrize("first, second, agreement", [
    ("yes", "yes", "same"), ("yes", "no", "conflict"), ("no", "not_stated", "differs")])
def test_answers_to_both_wordings_are_compared(first, second, agreement):
    [a] = engine.compare([answer(answer=first)], [answer(answer=second)])
    assert a["agreement"] == agreement and a["answer"] == first


def test_conflicting_answers_cannot_be_cited():
    cited = opinion(reasons=[{"kind": "fact", "text": "門市很多。", "answer_ids": ["Q1"]}])
    good = {**answer(), "check": "passed", "agreement": "same"}
    assert buffett.EXPERT.check_opinion(cited, sheet(), [good]) == []
    assert buffett.EXPERT.check_opinion(cited, sheet(), [{**good, "agreement": "conflict"}])


def test_every_question_is_answered_when_there_are_several_batches():
    ids = [f"Q{n}" for n in range(1, 2 * engine.BATCH + 2)]

    def ask(system, prompt, schema):
        return {"answers": [answer(id=id) for id in ids if f"=== {id}:" in prompt]}
    answers, _ = buffett.EXPERT.answer_questions(ask, [question(id) for id in ids],
                                          {id: [passage()] for id in ids})
    assert [a["id"] for a in answers] == ids and all(a["answer"] == "yes" for a in answers)


def test_a_figure_missing_for_the_latest_year_is_reported():
    data = company()
    rows = data["facts"]["us-gaap"]["OperatingIncomeLoss"]["units"]["USD"]
    del rows[-1]
    made = build(data, "TEST", "2026-12-18", 50.0)
    assert "N2 Operating income" in made.missing() and "N2 Operating income" in made.for_model()
    assert "N1 Revenue" not in made.missing()


def test_another_tag_fills_the_years_the_first_one_lacks():
    data = company()
    gaap = data["facts"]["us-gaap"]
    gaap["LongTermDebt"] = {"units": {"USD": [row("2025-01-31", 5e6, "2026-03-01")]}}
    gaap["LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities"] = {
        "units": {"USD": [row("2026-01-31", 7e6, "2026-03-01")]}}
    assert build(data, "TEST", "2026-12-18", 50.0).facts["N9"].values == {2025: 5, 2026: 7}


def long_company(**series):
    """Ten steady years with the given yearly figures, in millions, over the defaults."""
    years = range(2016, 2027)
    base = {"Revenues": 1000, "CostOfRevenue": 600, "NetIncomeLoss": 100,
            "OperatingIncomeLoss": 150, "NetCashProvidedByUsedInOperatingActivities": 130,
            "PaymentsToAcquirePropertyPlantAndEquipment": 30,
            "DepreciationDepletionAndAmortization": 20, "StockholdersEquity": 400,
            "LongTermDebt": 200} | series
    gaap = {}
    for tag, given in base.items():
        values = given if isinstance(given, list) else [given] * 11
        gaap[tag] = {"units": {"USD": [
            row(f"{y}-01-31", 1e6 * v, "2026-03-01",
                None if tag in ("StockholdersEquity", "LongTermDebt") else f"{y - 1}-02-01")
            for y, v in zip(years, values, strict=True)]}}
    cover = {"units": {"shares": [row("2026-02-28", 10e6, "2026-03-01")]}}
    return {"facts": {"us-gaap": gaap, "dei": {"EntityCommonStockSharesOutstanding": cover}}}


def long_sheet(price=100.0, ticker="TEST", **series):
    return build(long_company(**series), ticker, "2026-12-18", price)


def test_value_is_the_price_that_earns_the_return():
    # Growth at the later rate for ever is the textbook case: next year's earnings / (r - g).
    assert worth(100, 0.03, 0.10) == pytest.approx(103 / 0.07)
    assert growth_needed(103 / 0.07, 100, 0.10) == pytest.approx(0.03)
    assert growth_needed(1000, -5, 0.10) is None


def test_past_frequencies_follow_the_published_table():
    def real(g):
        return (1 + g) * 1.025 - 1
    assert how_often(real(0.10), 60_000)[0] == pytest.approx(22.4, abs=0.1)
    assert how_often(real(0.20), 60_000)[0] == pytest.approx(8.3, abs=0.1)
    assert how_often(real(0.15), 60_000)[0] == pytest.approx(8.3 + 7.05, abs=0.1)
    assert how_often(real(0.20), 1_000)[0] == pytest.approx(7.5, abs=0.1)


@pytest.mark.parametrize("market, verdict", [(500, "met"), (1500, "mixed"), (9000, "not_met")])
def test_margin_of_safety_compares_price_with_the_scenarios(market, verdict):
    made = value(market, (100, 120), {2016: 1000, 2026: 1000})
    assert made.scenarios[1].growth == 0 and made.verdict() == verdict


def test_base_growth_is_capped_and_losses_have_no_valuation():
    assert value(500, (100, 120), {2016: 100, 2026: 9000}).scenarios[1].growth == 0.10
    assert value(500, (-1, 120), {2016: 100, 2026: 9000}) is None


def test_figures_settle_two_principles():
    peers = [long_sheet(ticker=t, NetIncomeLoss=50) for t in ("A", "B")]
    better = long_sheet(NetIncomeLoss=[80] * 5 + [100] * 6, StockholdersEquity=350)
    assert verdicts(comparisons(better, peers))["returns_and_debt"] == "met"
    worse = long_sheet(NetIncomeLoss=[60] * 5 + [30] * 6)
    assert verdicts(comparisons(worse, peers))["returns_and_debt"] == "not_met"
    assert verdicts(comparisons(sheet(), []))["returns_and_debt"] == "unclear"
    cash = long_sheet(NetIncomeLoss=[80] * 5 + [100] * 6)
    assert verdicts(comparisons(cash, []))["owner_earnings"] == "met"


def test_a_verdict_decided_by_program_cannot_be_changed():
    problems = buffett.EXPERT.check_opinion(opinion(), sheet(), [], {"owner_earnings": "met"})
    assert len(problems) == 1 and "owner_earnings" in problems[0]


def test_the_reply_nearest_the_majority_is_used_and_splits_are_told():
    stances = iter(["neutral", "unfavorable", "neutral"])

    def ask(system, prompt, schema):
        return opinion(stance=next(stances))
    chosen, _, _, split = buffett.EXPERT.judge_again(ask, 3, sheet(), [])
    assert chosen["stance"] == "neutral" and sorted(split["stance"]) == [
        "neutral", "neutral", "unfavorable"]


def test_the_report_shows_the_gap_the_comparisons_and_what_was_not_confirmed():
    own, peers = long_sheet(), [long_sheet(ticker=t) for t in ("A", "B")]
    made = comparisons(own, peers)
    valuation = value(own.facts["M2"].values[2026], (90, 100), own.revenue)
    gaps = confirm(own, ["Revenue 1,000", "Net income 100"])
    add_context(own, peers, valuation)
    assert "N1 Revenue" not in gaps and "N2 Operating income" in gaps
    text = to_markdown(buffett.EXPERT, {
        "ticker": "TEST", "analysis_date": "2026-12-18", "model": "m", "filings": [],
        "opinion": opinion(), "answers": [], "figures": [], "problems": [], "peers": [
            {"ticker": "A", "named_in_report": True, "why": "同業。"}], "peers_used": ["A"],
        "decided": {}, "not_unanimous": {"stance": ["neutral", "unfavorable"]},
        "unconfirmed": gaps}, own, peers, made, valuation)
    assert "與股價的差距" in text and "同業中位數" in text and "三次判斷不一致：看法" in text
    assert "N2 Operating income" in text


def test_depreciation_is_added_up_where_no_total_is_tagged():
    data = long_company(Depreciation=12, AmortizationOfIntangibleAssets=3)
    del data["facts"]["us-gaap"]["DepreciationDepletionAndAmortization"]
    assert build(data, "TEST", "2026-12-18", 50.0).facts["N6"].values[2026] == 15


def test_old_figures_are_refused_and_other_income_tags_fill_gaps():
    data = long_company()
    with pytest.raises(ValueError, match="latest figures"):
        build(data, "TEST", "2027-12-18", 50.0)
    gaap = data["facts"]["us-gaap"]
    gaap["ProfitLoss"] = {"units": {"USD": gaap["NetIncomeLoss"]["units"]["USD"][-1:]}}
    del gaap["NetIncomeLoss"]["units"]["USD"][-1]
    assert build(data, "TEST", "2026-12-18", 50.0).facts["N3"].values[2026] == 100


def test_figures_listed_side_by_side_are_rejected():
    assert check_text("由 {N1@2025}、{N1@2026}", sheet(), [])
    assert not check_text("由 {N1@2025} 增至 {N1@2026}", sheet(), [])


def test_the_program_explains_the_margin_of_safety_itself():
    text = value(9000, (100, 120), {2016: 1000, 2026: 1000}).explain(90.0)
    assert "90.00 美元，高於樂觀情境的上限" in text and "每年成長 5.0%）最高為" in text
    written = opinion()
    explain_margin(written, text)
    mine = next(p for p in written["principles"] if p["principle"] == "margin_of_safety")
    assert mine["text"] == text


def test_only_the_value_expert_sorts_problems_and_the_report_shows_them():
    from stock_research.experts import gooaye, report
    assert "problems" in buffett.EXPERT.opinion_schema["properties"]
    assert "problems" not in gooaye.EXPERT.opinion_schema["properties"]
    lines = report.problem_lines(opinion(), sheet())
    assert any("[公司描述為暫時]" in line for line in lines)
    assert report.problem_lines({"problems": []}, sheet()) == []
    asked = [q for _, q in buffett.CORE if "dividends" in q]
    assert len(asked) == 1 and "suspend" in asked[0]


def test_a_year_ending_early_in_january_counts_as_the_year_before():
    from stock_research.experts.facts import fiscal_year
    assert fiscal_year("2011-01-02") == 2010
    assert fiscal_year("2011-12-31") == 2011
    assert fiscal_year("2026-01-25") == 2026


def test_a_year_with_zero_revenue_has_no_margin_but_other_years_keep_theirs():
    data = company()
    data["facts"]["us-gaap"]["Revenues"]["units"]["USD"][0]["val"] = 0
    facts = build(data, "TEST", "2026-12-18", 50.0).facts
    assert 2024 not in facts["C2"].values and 2024 not in facts["N1"].values
    assert 2025 not in facts["C4"].values
    assert facts["C2"].values[2026] == pytest.approx(12)
