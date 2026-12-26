from stock_research.verifier import check
from stock_research.verifier.__main__ import score


def test_verify_batches_and_marks_left_out_sentences(monkeypatch):
    calls = []

    def fake(system, text):
        calls.append(text)
        ids = [line[1:4] for line in text.splitlines() if line.startswith("[V")]
        return {"checks": [{"id": i, "verdict": "supported", "reason": ""} for i in ids[:-1]]
                + [{"id": "V99", "verdict": "supported", "reason": "not asked"}]}

    monkeypatch.setitem(check.BACKENDS, "fake", fake)
    items = [{"id": f"V{i:02d}", "question": "q", "claim": "c", "quotes": ["x"]} for i in range(1, 13)]
    found = check.verify(items, "fake")
    assert len(calls) == 2  # ten, then two
    assert set(found) == {i["id"] for i in items}
    assert found["V10"]["verdict"] == "cannot_tell" and found["V12"]["verdict"] == "cannot_tell"
    assert found["V01"]["verdict"] == "supported"


def test_score_counts_anything_but_supported_as_caught():
    cases = [{"id": "a", "kind": "correct"}, {"id": "b", "kind": "correct"},
             {"id": "c", "kind": "period"}, {"id": "d", "kind": "overreach"}]
    verdicts = {"a": {"verdict": "supported"}, "b": {"verdict": "partly"},
                "c": {"verdict": "cannot_tell"}, "d": {"verdict": "supported"}}
    result = score(cases, verdicts)
    assert result == {"catch": 0.5, "false_alarm": 0.5, "catch_overreach": 0.0, "catch_period": 1.0}
