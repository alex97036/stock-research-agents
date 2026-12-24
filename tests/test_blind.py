from stock_research.berkshire.blind_run import identified, leaks, score
from stock_research.berkshire.blinding import Blind, variants
from stock_research.experts import buffett
from stock_research.rag.edgar import with_older


def blind():
    made = Blind()
    made.add("Co", ["MERCK & CO., INC.", "Merck"], "MRK")
    made.add("Peer1", ["Pfizer Inc."], "PFE")
    return made


def test_names_and_tickers_are_hidden_and_put_back_exactly():
    text = "Merck & Co., Inc. (MRK) and MERCK compete with Pfizer (PFE). Merck's sales rose."
    b = blind()
    hidden = b.hide(text)
    assert "Merck" not in hidden and "MRK" not in hidden and "Pfizer" not in hidden
    assert b.show(hidden) == text and b.found(hidden) == []
    assert variants("DELTA AIR LINES, INC.") == ["DELTA AIR LINES, INC.", "DELTA AIR LINES"]


def test_ordinary_words_that_share_a_name_stay():
    b = Blind()
    b.add("Co", ["Charter"], "CHTR")
    assert b.hide("The company's charter was amended.") == "The company's charter was amended."


def test_the_model_sees_no_name_and_its_quotations_come_back_whole():
    b, sent = blind(), []

    def ask(system, prompt, schema):
        quoted = prompt[prompt.index("[Co-"):].split(" said")[0]
        return {"answers": [{"quote": quoted + " said sales rose"}]}
    reply = b.wrap(ask, sent)("system", "Merck & Co., Inc. said sales rose.", {})
    assert reply["answers"][0]["quote"] == "Merck & Co., Inc. said sales rose"
    assert "Merck" not in sent[0]
    done = {"case": {"ticker": "MRK"}, "names": ["Merck"]}
    assert leaks(done, sent[0]) == [] and leaks(done, "Merck said") == ["Merck"]


def test_older_pages_of_the_filing_list_are_added():
    first = {"filings": {"recent": {"form": ["10-Q"], "filingDate": ["2024-05-01"]},
                         "files": [{"name": "old.json"}]}}
    merged = with_older(first, lambda name: {"form": ["10-K"], "filingDate": ["2014-02-01"]})
    assert merged["filings"]["recent"]["form"] == ["10-Q", "10-K"]


def test_the_earlier_rules_differ_only_where_they_were_changed():
    before, now = buffett.BEFORE, buffett.EXPERT
    changed = [p.id for p, q in zip(before.principles, now.principles, strict=True) if p.rule != q.rule]
    assert changed == ["management", "margin_of_safety"]
    assert buffett.CAPITAL_RETURNS not in [t for _, t in before.core]
    assert not before.sorts_problems and now.sorts_problems


def result(kind, new, old, price="高估", guess="XYZ"):
    def judged(stances):
        return [{"opinion": {"stance": s}} for s in stances]
    return {"case": {"kind": kind, "ticker": "ABC"}, "new": judged(new), "before": judged(old),
            "price": price, "names": ["Abc Corp"], "probe": {"ticker": guess, "company": "Other"}}


def test_scoring_follows_the_written_rules():
    rows = [result("buy", ["favorable", "favorable"], ["neutral", "neutral"]),
            result("sell", ["unfavorable", "unfavorable"], ["neutral", "neutral"], "低估"),
            result("hold", ["neutral", "neutral"], ["neutral", "neutral"], guess="ABC")]
    made = score(rows)
    assert (made["new"], made["before"], made["program"]) == (2, 0, -2)
    assert made["repeat_changes"] == 0 and made["version_changes"] == 4
    assert made["verdict"] == "新規則較佳" and made["identified"] == 1
    assert identified(rows[2]) and not identified(rows[0])
    noisy = [result("buy", ["favorable", "unfavorable"], ["neutral", "favorable"]),
             result("sell", ["unfavorable", "favorable"], ["neutral", "unfavorable"])]
    assert score(noisy)["verdict"].startswith("無法判定")


def test_a_peer_without_a_price_at_the_time_is_left_out(tmp_path, monkeypatch):
    from stock_research.experts import peers
    monkeypatch.setattr(peers, "company_facts", lambda *args: {})

    def price(ticker, as_of):
        raise LookupError(f"no share price of {ticker} was found for {as_of}")
    assert peers.load(["CABO"], "2015-03-31", {"CABO": 1}, tmp_path, price) == []


def test_hiding_from_many_threads_gives_each_spelling_its_own_placeholder():
    import sys
    from concurrent.futures import ThreadPoolExecutor

    made = Blind()
    made.add("Co", [f"Firm{i} Alpha" for i in range(60)], "ZZZ")
    texts = [f"Firm{i} Alpha reported" for i in range(60)] * 4
    interval = sys.getswitchinterval()
    sys.setswitchinterval(1e-6)  # switch threads often, so a race shows up
    try:
        with ThreadPoolExecutor(max_workers=8) as pool:
            hidden = list(pool.map(made.hide, texts))
    finally:
        sys.setswitchinterval(interval)
    assert len({h.split()[0] for h in hidden}) == 60
    assert [made.show(h) for h in hidden] == texts
