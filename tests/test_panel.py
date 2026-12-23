import json

import pytest
from test_experts import answer as plain_answer
from test_experts import opinion, sheet

from stock_research.experts import contrarian, gooaye, panel, trading, trend
from stock_research.experts.buffett import EXPERT as BUFFETT
from stock_research.experts.panel import EXPERTS, Material, discuss, without_prices
from stock_research.experts.panel_report import in_yi

GOOAYE = gooaye.EXPERT
DECISION = ("**Rating**: Overweight\n\n**Investment Thesis**: Revenue of $115.8 billion supports a "
            "position. RSI of 46.1 is below 50.\n\n**Time Horizon**: Weeks to months")


def answer():
    return plain_answer(principle="story", question="How many stores?", check="passed",
                        agreement="same")


def closes(*values):
    days = [f"2026-{m:02d}-{d:02d}" for m in range(1, 13) for d in range(1, 29)][-len(values):]
    return list(zip(days, values, strict=True))


def view(expert=BUFFETT, **change):
    return opinion(principles=[{"principle": p.id, "verdict": "mixed", "text": "有好有壞。",
                                "answer_ids": []} for p in expert.principles], **change)


def decided_view(expert, schema, **change):
    made = {k: v for k, v in view(expert, **change).items() if k in schema["properties"]}
    assert set(schema["required"]) == set(made)
    return made


def test_a_question_two_experts_share_is_asked_once():
    def ask(system, prompt, schema):
        return {"questions": [{"principle": schema["properties"]["questions"]["items"]
                               ["properties"]["principle"]["enum"][0], "question": "New?", "why": ""}]}
    first = BUFFETT.plan_questions(ask, sheet())
    second = GOOAYE.plan_questions(ask, sheet(), first)
    texts = [q["question"] for q in first + second if q["core"]]
    assert len(texts) == len(set(texts))
    assert len(second) == 6 and second[0]["id"] == "G1"
    # Both experts' questions together must fit one tested reading of the report.
    assert len([q for q in first if q["core"]]) + BUFFETT.extra + 5 + GOOAYE.extra <= 27


def test_the_gooaye_view_cannot_be_favorable_without_a_story():
    problems = GOOAYE.check_opinion(view(GOOAYE, stance="favorable"), sheet(), [])
    assert problems == ["favorable needs story to be met"]


@pytest.mark.parametrize("values, wanted", [
    ([100] * 200 + [150], "met"), ([100] * 200 + [50], "not_met"),
    ([200] * 150 + [100] * 50 + [110], "mixed"), ([100] * 60, "unclear")])
def test_whether_the_market_agrees_is_worked_out_by_program(values, wanted):
    assert trend.verdict(closes(*values)) == wanted


def test_price_figures_are_kept_from_the_value_expert():
    s = sheet()
    s.facts |= trend.figures(closes(*[100] * 199, 200, 150))
    assert s.facts["T4"].values == {2026: pytest.approx(25)}
    assert s.facts["T2"].values[2026] == pytest.approx((198 * 100 + 350) / 200)
    assert "T1" not in without_prices(s).facts and "N1" in without_prices(s).facts


@pytest.mark.parametrize("rating, wanted", [
    ("Buy", "favorable"), ("Overweight", "favorable"), ("Hold", "neutral"),
    ("Underweight", "unfavorable"), ("Sell", "unfavorable"), ("REVIEW", "insufficient_data")])
def test_ratings_are_turned_into_the_shared_stance(rating, wanted):
    assert trading.stance(rating) == wanted


CALLS = [{"tool": "get_income_statement", "input": {}, "output": (
              "# Income Statement (quarterly), USD in millions unless the column says otherwise\n"
              "Period,Revenue,Cost\n2026-10-25,115844,29168\n")},
         {"tool": "get_indicators", "input": {"indicator": "rsi"}, "output": "2026-12-18: 46.1398"},
         {"tool": "get_indicators", "input": {"indicator": "vwma"}, "output": "134.35"}]


def test_numbers_are_looked_for_in_what_the_tools_returned():
    text = "Revenue $115.8 billion or $115.8B, RSI 46.1, cost $29.2 billion, 50-day, in 2026."
    assert trading.unsourced(text, CALLS) == []
    assert trading.unsourced("Revenue $118.5 billion, RSI 47.2, margin 74.8%", CALLS) == [
        "$118.5 billion", "47.2", "74.8%"]


def test_indicators_that_were_never_asked_for_are_told():
    assert trading.unknown_indicators("RSI and MACD", CALLS) == ["MACD"]
    chosen = "### Indicator selection\n\nThe indicators are rsi and boll.\n"
    assert trading.claimed_but_not_asked(chosen, CALLS) == ["boll"]


def restated(**change):
    return {"horizon": "weeks_to_months", "plain_summary": "營收強，但動能偏弱。",
            "reasons": [{"kind": "fact", "text": "營收為 115.8 billion 美元。",
                         "quotes": ["Revenue of $115.8 billion"]}],
            "key_assumption": "營收維持。", "falsifiers": [
                {"metric": "營收", "condition": "下降", "check_when": "下一季"}],
            "missing_data": []} | change


def test_a_restated_decision_must_quote_the_decision():
    run = {"final_trade_decision": DECISION, "rating": "Overweight"}
    good = trading.restate(lambda *_: restated(), run)
    assert good["problems"] == [] and good["opinion"]["stance"] == "favorable"
    assert good["opinion"]["confidence"] == "not_provided"
    wrong = [{"kind": "fact", "text": "營收為 120 億。", "quotes": ["Revenue fell"]}]
    assert len(trading.restate(lambda *_: restated(reasons=wrong), run)["problems"]) == 2


def challenge(target, **change):
    return {"target": target, "type": "missing_risk", "argument": "未提及毛利率 {C1@2026}。",
            "answer_ids": [], "severity": "medium"} | change


OVERTURN = {"text": "需求下降。", "answer_ids": [], "check_when": "下一季財報"}


@pytest.mark.parametrize("change, word", [
    ({}, None), ({"argument": "沒有依據的說法。"}, "no evidence"),
    ({"argument": "毛利率只有 12%。", "answer_ids": ["Q1"]}, "12"),
    ({"answer_ids": ["Q9"]}, "Q9")])
def test_challenges_need_evidence(change, word):
    made = contrarian.challenge(
        lambda *_: {"challenges": [challenge("buffett:1", **change)], "overturn": OVERTURN},
        sheet(), {"buffett": view()}, [answer()], "")
    assert made["challenges"][0]["id"] == "D1"
    assert (not made["problems"]) if word is None else any(word in p for p in made["problems"])


def test_the_contrarian_and_the_replies_see_all_that_was_said_and_the_notices():
    seen = []

    def ask(system, prompt, schema):
        seen.append(prompt)
        return ({"challenges": [challenge("buffett:1")], "overturn": OVERTURN}
                if schema["title"] == "Challenges" else reply())
    said = view()
    said["principles"][0]["text"] = "已提到客戶集中。"
    contrarian.challenge(ask, sheet(), {"buffett": said}, [], "NOTICE")
    contrarian.respond(ask, sheet(), "buffett", said, [{"id": "D1", **challenge("buffett:1")}], [],
                       BUFFETT, background="NOTICE")
    assert all("已提到客戶集中。" in prompt and "NOTICE" in prompt for prompt in seen)


def test_every_expert_is_challenged_and_the_contrarian_has_no_stance():
    sent = []

    def ask(system, prompt, schema):
        sent.append(json.dumps(schema))
        return {"challenges": [challenge("buffett:1")], "overturn": OVERTURN}
    made = contrarian.challenge(ask, sheet(), {"buffett": view(), "gooaye_inspired": view(GOOAYE)},
                                [], "")
    assert "0 challenges for gooaye_inspired" in made["problems"][0]
    assert "stance" not in sent[0]


def reply(**change):
    return {"replies": [{"id": "D1", "response": "partly_accept", "reason": "確有遺漏。",
                         "answer_ids": []}], "stance": "unfavorable",
            "stance_reason": "毛利率 {C1@2026} 偏低。", "stance_answer_ids": []} | change


@pytest.mark.parametrize("change, after, withheld", [
    ({}, "unfavorable", None),
    ({"stance_reason": "改變想法。"}, "neutral", "unfavorable"),
    ({"stance": "favorable"}, "neutral", "favorable"),
    ({"replies": [{"id": "D1", "response": "reject", "reason": "無誤。", "answer_ids": []}]},
     "neutral", "unfavorable")])
def test_a_stance_changes_only_with_evidence(change, after, withheld):
    made = contrarian.respond(lambda *_: reply(**change), sheet(), "buffett", view(),
                              [{"id": "D1", **challenge("buffett:1")}], [], BUFFETT)
    assert (made["after"], made["withheld"]) == (after, withheld)


def test_the_rating_of_tradingagents_cannot_be_changed_by_the_reply():
    def ask(system, prompt, schema):
        assert schema["properties"]["stance"]["enum"] == ["favorable"] and DECISION in prompt
        return reply(stance="favorable", stance_reason="營收為 115.8 billion。")
    made = contrarian.respond(ask, sheet(), "tradingagents", view(stance="favorable"),
                              [{"id": "D1", **challenge("tradingagents:1")}], [], None, DECISION)
    assert made["after"] == "favorable" and made["problems"] == []


def test_large_sums_are_shown_in_the_same_unit_without_false_precision():
    assert in_yi("營收 $115.8 billion 美元，現金 29 billion") == "營收 1,158 億美元，現金 290 億美元"
    assert in_yi("$1.25 trillion；$350 million；46.1") == "12,500 億美元；3.50 億美元；46.1"


class Model:
    """Stands in for ChatGPT: a valid reply to each kind of request, told apart by its schema."""

    def __init__(self, stop_at=None):
        self.asked, self.stop_at = [], stop_at

    def __call__(self, system, prompt, schema):
        kind = schema["title"]
        self.asked.append(kind)
        if kind == self.stop_at:
            raise RuntimeError("usage limit")
        if kind == "Opinion":
            expert = next(e for e in EXPERTS.values() if e.opinion_schema == schema)
            return decided_view(expert, schema)
        if kind == "Restated":
            return restated()
        if kind == "Challenges":
            return {"challenges": [challenge(f"{id}:1") for id in panel.TITLES],
                    "overturn": OVERTURN}
        if kind == "Replies":
            [id] = schema["properties"]["replies"]["items"]["properties"]["id"]["enum"]
            return reply(replies=[{"id": id, "response": "reject", "reason": "原判斷已考慮。",
                                   "answer_ids": []}],
                         stance=schema["properties"]["stance"]["enum"][0 if id == "D3" else 1],
                         stance_reason="未改變。")
        return {"business": {"text": "銷售商品。", "answer_ids": []}, "agreements": [
            {"text": "毛利率重要。", "points": ["buffett:1", "gooaye_inspired:1"], "answer_ids": []}],
            "differences": []}


def material(ran):
    return Material(sheet(), "", {}, look_up=lambda: [answer()], look_further=lambda views: [answer()],
                    run_tradingagents=lambda: ran.append(1) or {
                        "final_trade_decision": DECISION, "rating": "Overweight"})


def test_a_discussion_that_stopped_goes_on_without_asking_again():
    state, ran, saved = {}, [], []
    with pytest.raises(RuntimeError):
        discuss(Model("Challenges"), material(ran), list(panel.TITLES), state,
                lambda: saved.append(1))
    state = json.loads(json.dumps(state))  # as it would be read back from the file
    later = Model()
    discuss(later, material(ran), list(panel.TITLES), state, lambda: saved.append(1))
    assert later.asked == ["Challenges", "Replies", "Replies", "Replies", "Minutes"]
    assert len(ran) == 1 and len(saved) == 4 + 5
    assert state["replies"]["tradingagents"]["after"] == "favorable"
    assert not any(made["problems"] for group in ("opinions", "replies", "discussion")
                   for made in state[group].values())


def test_a_point_of_agreement_needs_two_experts():
    def ask(system, prompt, schema):
        return {"business": {"text": "銷售商品。", "answer_ids": []}, "differences": [], "agreements": [
            {"text": "一致。", "points": ["buffett:1", "buffett:assumption"], "answer_ids": []}]}
    state = {"discussion": {"challenges": {"challenges": []}}}
    made = panel.summarise(ask, sheet(), {"buffett": view(), "gooaye_inspired": view(GOOAYE)},
                           state, [])
    assert "at least two" in made["problems"][0]
