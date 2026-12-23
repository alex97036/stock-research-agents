import json
from dataclasses import replace

import pytest
from test_experts import passage as plain_passage

from stock_research.experts import latest, model, research
from stock_research.experts.buffett import EXPERT
from stock_research.experts.engine import newer, outdated, quotations, show_answers
from stock_research.experts.research import Research


def passage(**change):
    return replace(plain_passage(), **change)


class Index:
    def __init__(self, *passages):
        self.passages = list(passages)

    def whole_filing(self, ticker, as_of, report="annual"):
        found = [p for p in self.passages if (p.form == "10-Q") == (report == "quarterly")]
        if not found:
            raise LookupError(report)
        return found

    def get(self, id):
        return next(p for p in self.passages if p.id == id)


QUESTION = {"id": "Q1", "principle": "understandable", "question": "How many stores?", "why": "",
            "core": True}
FOUND = {"id": "Q1", "answer": "yes", "finding": "共有 5,200 家門市。",
         "quotes": [{"passage": "P1", "quote": "We operate 5,200 stores."}]}


class Model:
    def __init__(self, reads=("P1",)):
        self.reads, self.asked = reads, []

    def __call__(self, system, prompt, schema):
        kind = schema["title"]
        self.asked.append(kind)
        if kind == "Found":
            return {"found": [{"id": "Q1", "passages": list(self.reads)}]}
        if kind == "Reworded":
            return {"questions": [{"id": "Q1", "question": "What is the store count?"}]}
        if "[P1]" in prompt:
            return {"answers": [FOUND]}
        return {"answers": [{"id": "Q1", "answer": "not_stated", "finding": "未說明。", "quotes": []}]}


@pytest.fixture
def index():
    return Index(passage(), passage(id=2, text="Competition is intense."))


def run(tmp_path, monkeypatch, index, ask, local=lambda *a, **k: [], **options):
    monkeypatch.setattr(research, "find", local)
    made = Research(tmp_path / "search.json", ask, index, "TEST", "2026-12-18",
                    options.pop("thorough", False))
    made.ask_for(EXPERT, lambda asked: [QUESTION])
    return made.look_up((EXPERT,), **options)


def test_the_report_is_read_once_and_each_question_answered_once(tmp_path, monkeypatch, index):
    ask = Model()
    [a] = run(tmp_path, monkeypatch, index, ask)
    assert ask.asked == ["Found", "Answers"]
    assert a["answer"] == "yes" and a["agreement"] == "once"


def test_a_thorough_run_still_reads_and_answers_twice(tmp_path, monkeypatch, index):
    ask = Model()
    [a] = run(tmp_path, monkeypatch, index, ask, thorough=True)
    assert sorted(ask.asked) == ["Answers", "Answers", "Found", "Found", "Reworded"]
    assert a["agreement"] == "same"


def test_a_gap_is_searched_again_in_other_words(tmp_path, monkeypatch, index):
    def local(index, question, ticker, as_of, reword=None):
        return [(1, index.get(1))] if reword else []
    [a] = run(tmp_path, monkeypatch, index, Model(reads=("P2",)), local)
    assert a["answer"] == "yes"


def test_the_contrarian_can_search_without_reading_the_whole_report(tmp_path, monkeypatch, index):
    ask = Model()
    run(tmp_path, monkeypatch, index, ask, lambda *a, **k: [(1, index.get(1))], read_whole=False)
    assert ask.asked == ["Answers"]


def test_answers_are_reused_only_while_the_filing_is_the_same(tmp_path, monkeypatch, index):
    old = tmp_path / "old"
    old.mkdir()
    run(old, monkeypatch, index, Model())
    same = Research(tmp_path / "a.json", None, index, "TEST", "2026-12-18")
    assert same.reuse([old], "Q") == old and same.answers[0]["answer"] == "yes"
    newer = Index(passage(id=7), passage(id=8))
    other = Research(tmp_path / "b.json", None, newer, "TEST", "2027-12-18")
    assert other.reuse([old], "Q") is None and other.answers == []


def test_usage_is_added_up_by_kind(tmp_path, monkeypatch):
    monkeypatch.setattr(model, "usage_log", tmp_path / "usage.jsonl")
    for cached in (0, 40):
        model._record("Found", {"input_tokens": 100, "output_tokens": 5,
                                "input_token_details": {"cache_read": cached}})
    model._record("TradingAgents", {"calls": 12, "input_tokens": 9, "output_tokens": 1})
    used = model.usage_so_far()
    assert used["Found"] == {"calls": 2, "input": 200, "cached": 40, "output": 10}
    assert used["TradingAgents"]["calls"] == 12
    assert json.loads((tmp_path / "usage.jsonl").read_text().splitlines()[0])["kind"] == "Found"


LATER = {"id": "Q1", "status": "changed", "answer": "yes", "finding": "季末共有 5,900 家門市。",
         "quotes": [{"passage": "P9", "quote": "We now operate 5,900 stores."}]}


class LaterModel(Model):
    """Also reads the quarterly report, in which the number of stores has changed."""

    def __call__(self, system, prompt, schema):
        if schema["title"] == "Updates":
            self.asked.append("Updates")
            self.prompt = prompt
            return {"updates": [LATER]}
        if schema["title"] == "Answers" and "=== U1" in prompt:
            self.asked.append("New")
            ids = sorted({w[4:6] for w in prompt.split("\n") if w.startswith("=== U")})
            return {"answers": [{"id": id, "answer": "not_stated", "finding": "未說明。",
                                 "quotes": []} for id in ids]}
        return super().__call__(system, prompt, schema)


def quarterly(**change):
    return passage(**{"id": 9, "form": "10-Q", "accession": "q3", "period": "2026-10-31",
                      "text": "We now operate 5,900 stores.", **change})


def later_search(index, question, ticker, as_of, reword=None, report="annual"):
    return [(1.0, p) for p in index.passages if p.form == "10-Q"] if report == "quarterly" else []


def test_the_quarterly_report_updates_answers_and_brings_its_own(tmp_path, monkeypatch):
    ask = LaterModel()
    answers = run(tmp_path, monkeypatch, Index(passage(), quarterly()), ask, later_search)
    assert answers[0]["answer"] == "yes" and answers[0]["quotes"][0]["passage"] == "P1"
    assert answers[0]["update"]["status"] == "changed"
    assert answers[0]["update"]["period"] == "2026-10-31"
    assert [a["id"] for a in answers[1:]] == [q["id"] for q in latest.questions()]
    asked = len(ask.asked)
    again = Research(tmp_path / "search.json", ask, Index(passage(), quarterly()), "TEST",
                     "2026-12-18")
    assert again.look_up((EXPERT,)) == answers and len(ask.asked) == asked


def test_annual_answers_are_reused_but_not_an_older_quarters_update(tmp_path, monkeypatch):
    folder = tmp_path / "old"
    folder.mkdir()
    run(folder, monkeypatch, Index(passage(), quarterly()), LaterModel(), later_search)
    same = Research(tmp_path / "a.json", None, Index(passage(), quarterly()), "TEST", "2026-12-18")
    same.reuse([folder], "Q")
    assert same.answers[0]["update"]["status"] == "changed" and len(same.answers) == 9
    next_one = quarterly(id=19, accession="q1", period="2027-04-30")
    other = Research(tmp_path / "b.json", None, Index(passage(), next_one), "TEST", "2027-06-18")
    other.reuse([folder], "Q")
    assert [a["id"] for a in other.answers] == ["Q1"] and "update" not in other.answers[0]


def test_an_update_that_misquotes_is_sent_back_and_then_not_used():
    asked = []

    def ask(system, prompt, schema):
        asked.append(prompt)
        return {"updates": [LATER | {"quotes": [{"passage": "P9", "quote": "about 6,000"}]}]}

    made = latest.update(ask, [FOUND | {"question": "How many stores?"}], {"Q1": [quarterly()]},
                         "2026-10-31")["Q1"]
    assert len(asked) == 2 and made["check"] == "failed"
    assert newer({"update": made}) is None


def test_questions_about_a_year_are_put_to_the_quarterly_report_about_the_quarter():
    assert latest.wording("What were inventories at the end of fiscal 2026?") == (
        "What were inventories at the end of the latest quarter?")
    assert latest.wording("How much is due in the fiscal year after fiscal 2026?") == (
        "How much is due within the next year?")
    assert "company's latest quarter statement" in latest.wording(
        "the company's fiscal 2026 statement of cash flows")


def test_a_changed_figure_may_not_be_given_without_the_newer_one():
    a = {**FOUND, **QUESTION, "check": "passed", "agreement": "once",
         "update": {**LATER, "check": "passed", "period": "2026-10-31"}}
    quoted = quotations([a])
    assert outdated("公司有 5,200 家門市。", ["Q1"], quoted)
    assert not outdated("門市由 5,200 家增至 5,900 家。", ["Q1"], quoted)
    assert not outdated("公司門市眾多。", ["Q1"], quoted)
    assert "LATER, quarter ended 2026-10-31 (changed)" in show_answers([a])
    a["update"]["status"] = "confirmed"
    assert not outdated("公司有 5,200 家門市。", ["Q1"], quotations([a]))


def test_figures_must_stand_where_their_numbers_belong():
    from stock_research.experts.checks import check_text
    from stock_research.experts.facts import Fact, FactSheet

    sheet = FactSheet("X", "2026-12-18", {2026: ""}, {
        f"S{n}": Fact(f"S{n}", "multiple", "times", {2026: 20.0 + n}) for n in (17, 18)})
    assert check_text("倍數低於最低值。{S18@2026}{S17@2026}", sheet, [])
    assert check_text("倍數低於最低值。{S18@2026}", sheet, [])
    assert not check_text("倍數低於最低值 {S18@2026}，也低於中位數 {S17@2026}。", sheet, [])


def test_a_reused_run_still_asks_a_core_question_added_since(tmp_path):
    from stock_research.experts.buffett import EXPERT
    from stock_research.experts.research import Research

    class Index:
        def whole_filing(self, *args):
            return []

    research = Research(tmp_path / "search.json", None, Index(), "MSFT", "2026-12-18")
    old = [{"id": f"Q{n}", "principle": p, "question": t.format(year=2026), "why": "", "core": True}
           for n, (p, t) in enumerate(EXPERT.core, 1) if "dividends" not in t]
    research.saved["questions"] = [*old, {"id": "Q20", "principle": "management",
                                          "question": "Extra?", "why": "", "core": False}]
    research.ask_for(EXPERT, lambda asked: [], 2026)
    added = research.saved["questions"][-1]
    assert added["id"] == "Q21" and "dividends in fiscal 2026" in added["question"]
    research.ask_for(EXPERT, lambda asked: [], 2026)  # nothing more the second time
    assert research.saved["questions"][-1]["id"] == "Q21"


def test_the_price_is_also_set_against_the_company_own_usual_multiple():
    from stock_research.experts.current import Price
    price = Price(452.15, (16.0, 17.0), "低", "")
    assert "28.3 倍，低於自身過去十年的中位數 32.8 倍" in price.against_own(32.81)
    assert price.against_own(None) == ""
