import hashlib
import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from stock_research.rag.chunking import MAX_CHARS, chunk_blocks, read_blocks
from stock_research.rag.edgar import Filing, latest_filing
from stock_research.rag.find import find
from stock_research.rag.full_read import full_read, parts
from stock_research.rag.index import FilingIndex
from stock_research.rag.rerank import score_from_logprobs

BOLD = 'style="font-weight:700"'
PLAIN = 'style="font-weight:400"'
BREAK = '<hr style="page-break-after:always"/>'


def bold(text):
    return f"<div><span {BOLD}>{text}</span></div>"


def plain(text):
    return f"<div><span {PLAIN}>{text}</span></div>"


def chunks_of(*parts):
    return chunk_blocks(read_blocks(f"<html><body>{''.join(parts)}</body></html>"))


def filing(accession="0001", filed="2026-02-25", ticker="NVDA"):
    return Filing(ticker, 1, "10-K", accession, filed, "2026-01-25", "https://example.test/a.htm")


def embed(texts):
    """Deterministic bag-of-words vectors, so tests need no model."""
    vectors = np.full((len(texts), 64), 1e-3, dtype=np.float32)
    for row, text in enumerate(texts):
        for word in text.lower().split():
            vectors[row, int(hashlib.md5(word.encode()).hexdigest(), 16) % 64] += 1
    return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)


@pytest.fixture
def index():
    return FilingIndex(":memory:", embed, lambda q: embed([q])[0])


def test_passages_keep_item_heading_and_page():
    chunks = chunks_of(bold("Item 1. Business"), plain("We sell chips."), BREAK,
                       bold("Item 1A. Risk Factors"), bold("Supply may fall short."),
                       plain("Lead times are long."))
    assert [(c.item, c.heading, c.page_start, c.text) for c in chunks] == [
        ("1", "Business", 1, "We sell chips."),
        ("1A", "Supply may fall short.", 2, "Lead times are long.")]


def test_paragraph_cut_by_a_page_break_is_rejoined():
    chunks = chunks_of(plain("Demand for our"), plain("12"), BREAK, plain("Table of Contents"),
                       plain("products may fall."))
    assert [c.text for c in chunks] == ["Demand for our products may fall."]


def printed(top, text, weight="normal"):
    """One printed line of a filing converted from PDF."""
    return (f'<div style="line-height:10pt;top:{top}pt;width:612pt"><span style="font-size:10pt;'
            f'font-weight:{weight}"><span style="background-color:inherit">{text}</span>'
            '</span></div>')


def test_lines_placed_by_coordinates_become_paragraphs():
    sheet = '<div style="--position:absolute;height:792pt">{}</div>'
    number = printed(40, "x").replace(">x<", ">13. <")
    title = number.replace("</span></span></div>",
                           '</span></span><span style="font-weight:bold">INVENTORIES</span></div>')
    chunks = chunks_of(
        sheet.format(printed(10, "ITEM 16K.", "bold") + title + printed(64, "Stock is counted")
                     + printed(76, "every year.") + printed(100, "Demand for our")
                     + printed(700, "F - 28")),
        sheet.format(printed(10, "chips may fall.")))
    assert [(c.item, c.heading, c.page_start, c.text) for c in chunks] == [
        ("16K", "13. INVENTORIES", 1,
         "Stock is counted every year.\nDemand for our chips may fall.")]


def table(*rows):
    """Rows of (text, colspan) cells."""
    return "<div><table>" + "".join(
        "<tr>" + "".join(f'<td colspan="{span}">{text}</td>' for text, span in row) + "</tr>"
        for row in rows) + "</table></div>"


CASH_FLOW = table(
    [("", 1), ("Year ended January 31,", 5)],
    [("(In millions)", 1), ("2026", 2), ("", 1), ("2025", 2)],
    [("Operating activities:", 1)],
    [("Cash from operations", 1), ("$", 1), ("41", 1), ("", 1), ("$", 1), ("36", 1)],
    [("Capital spending", 1), ("(26", 1), (")", 1), ("", 1), ("(23", 1), (")", 1)],
    [("Margin", 1), ("4.2", 1), ("%", 1), ("", 1), ("—", 2)])


def test_table_rows_keep_their_column_names():
    chunks = chunks_of(bold("Cash"), plain("Spending rose. It was as follows:"), CASH_FLOW)
    found = next(c for c in chunks if c.text.startswith("Table:"))
    assert found.heading == "Cash"
    assert found.text.split("\n") == [
        "Table: It was as follows:", "(In millions)", "Operating activities:",
        "Cash from operations: Year ended January 31, 2026 $41; Year ended January 31, 2025 $36",
        "Capital spending: Year ended January 31, 2026 (26); Year ended January 31, 2025 (23)",
        "Margin: Year ended January 31, 2026 4.2%; Year ended January 31, 2025 —"]


def test_column_names_below_a_row_of_years_are_not_data():
    region = table([("", 1), ("2026", 2), ("2025", 2)],
                   [("Region", 1), ("Revenue", 1), ("Share", 1), ("Revenue", 1), ("Share", 1)],
                   [("", 1), ("(NT$ in millions)", 4)],
                   [("Asia", 1), ("17", 1), ("8%", 1), ("28", 1), ("9%", 1)])
    ratings = table([("Agency", 1), ("Short term", 1), ("Long term", 1)],
                    [("Moody's", 1), ("P", 1), ("Aa", 1)])
    regions, agencies = (c.text for c in chunks_of(region, ratings))
    assert regions == ("Table:\n(NT$ in millions)\nAsia: 2026 Revenue 17; 2026 Share 8%; "
                       "2025 Revenue 28; 2025 Share 9%")
    assert agencies == "Table:\nMoody's: Short term P; Long term Aa"


def test_table_is_named_by_the_short_label_before_it():
    chunks = chunks_of(bold("U.S. Segment"), plain("International Segment Years Ended"), CASH_FLOW)
    assert any(c.text.startswith("Table: International Segment Years Ended") for c in chunks)


def test_table_does_not_change_the_text_around_it():
    text = [plain("Demand for our"), BREAK, plain("products may fall."), plain("Costs rose.")]
    assert [c.text for c in chunks_of(text[0], CASH_FLOW, *text[1:])
            if not c.text.startswith("Table:")] == [c.text for c in chunks_of(*text)]


def test_split_table_repeats_its_caption_units_and_section():
    rows = [[(f"Row {n}", 1), (f"{n},000", 2), ("", 1), ("1", 2)] for n in range(60)]
    chunks = chunks_of(plain("Costs were:"), table(
        [("(In millions)", 1), ("2026", 2), ("", 1), ("2025", 2)], [("Costs", 1)], *rows))
    chunks = [c for c in chunks if c.text.startswith("Table:")]
    assert len(chunks) > 1
    assert all(c.text.startswith("Table: Costs were:\n(In millions)\nCosts\nRow")
               and len(c.text) <= MAX_CHARS for c in chunks)
    assert sum(c.text.count("Row ") for c in chunks) == 60


def test_item_title_laid_out_as_a_table_is_still_a_heading():
    title = ("<table><tr><td></td></tr><tr><td><div>ITEM 1A.</div></td>"
             "<td><div>RISK FACTORS</div></td></tr></table>")
    contents = ("<table><tr><td>Item 1. Business</td></tr><tr><td>Item 2. Properties</td></tr>"
                "</table>")
    chunks = chunks_of(contents, f"<div>{title}</div>", plain("Lead times are long."))
    assert [(c.item, c.heading, c.text) for c in chunks] == [
        ("1A", "RISK FACTORS", "Lead times are long.")]


def test_running_header_does_not_replace_the_heading():
    pages = [BREAK + bold("Notes") + plain(f"Detail {n}.") for n in range(6)]
    assert {c.heading for c in chunks_of(bold("Note 16 - Segments"), *pages)} == {
        "Note 16 - Segments"}


def test_long_paragraph_is_split_without_losing_text():
    sentences = [f"Sentence number {n} describes a risk." for n in range(100)]
    chunks = chunks_of(plain(" ".join(sentences)))
    assert len(chunks) > 1
    assert all(len(c.text) <= MAX_CHARS for c in chunks)
    assert " ".join(c.text for c in chunks).split() == " ".join(sentences).split()


def test_latest_filing_ignores_filings_after_the_analysis_date():
    recent = {"form": ["10-K", "10-Q", "10-K"],
              "filingDate": ["2027-02-25", "2026-12-09", "2026-02-25"],
              "reportDate": ["2027-01-25", "2026-10-25", "2026-01-25"],
              "accessionNumber": ["0-3", "0-2", "0-1"],
              "primaryDocument": ["c.htm", "b.htm", "a.htm"]}
    submissions = {"cik": "1045810", "filings": {"recent": recent}}
    assert latest_filing(submissions, "NVDA", "10-K", "2026-12-18").accession == "0-1"
    with pytest.raises(LookupError):
        latest_filing(submissions, "NVDA", "10-K", "2025-01-01")


@pytest.mark.parametrize("mode", ["keyword", "semantic", "hybrid"])
def test_search_excludes_later_filings_and_other_companies(index, mode):
    for document in (filing("old"), filing("later", filed="2026-12-30"),
                     filing("other", ticker="AMD")):
        index.add(document, chunks_of(plain(f"Inventory risk in {document.accession}.")))
    found = index.search("inventory risk", "NVDA", "2026-12-18", mode)
    assert [p.accession for p in found] == ["old"]


def test_indexing_a_filing_again_replaces_it(index):
    index.add(filing(), chunks_of(plain("Inventory is high.")))
    index.add(filing(), chunks_of(plain("Inventory is low.")))
    for mode in ("keyword", "semantic", "hybrid"):
        found = index.search("inventory", "NVDA", "2026-12-18", mode)
        assert [p.text for p in found] == ["Inventory is low."]


def test_question_punctuation_is_not_search_syntax(index):
    index.add(filing(), chunks_of(plain("Inventory is high.")))
    assert index.search('inventory* AND "NEAR(', "NVDA", "2026-12-18", "keyword")
    assert index.search("???", "NVDA", "2026-12-18", "keyword") == []


def test_quote_must_be_word_for_word(index):
    index.add(filing(), chunks_of(plain("Sales to one customer were 22% of revenue.")))
    passage = index.search("customer", "NVDA", "2026-12-18")[0]
    assert index.quote_is_verbatim(passage.id, "one customer  were\n22%")
    assert not index.quote_is_verbatim(passage.id, "one customer were 23%")
    assert not index.quote_is_verbatim(passage.id, " ")


@pytest.mark.parametrize(("name", "count"), [("nvda_10k_2026", 46), ("tsm_20f_2025", 40),
                                             ("wmt_10k_2026", 48), ("tables", 24)])
def test_evaluation_questions_are_well_formed(name, count):
    path = Path(__file__).parents[1] / f"evals/rag/{name}.json"
    questions = json.loads(path.read_text(encoding="utf-8"))["questions"]
    assert len({q["id"] for q in questions}) == len(questions) == count
    for q in questions:
        in_text = q.get("answer_in", "text") == "text"
        assert bool(q["evidence"]) == in_text and all(q["evidence"])


def test_rerank_score_adds_up_spellings_of_yes_and_no():
    top = [{"token": "Yes", "logprob": -1.0}, {"token": " yes", "logprob": -1.0},
           {"token": "No", "logprob": -1.0}, {"token": "Maybe", "logprob": -0.1}]
    assert score_from_logprobs(top) == pytest.approx(np.log(2))
    assert score_from_logprobs(top[:1]) > 0 > score_from_logprobs(top[2:])


def test_find_adds_passages_reached_only_by_other_wordings(index, monkeypatch):
    monkeypatch.setattr("stock_research.rag.find.OWN_WORDING", 1)
    monkeypatch.setattr("stock_research.rag.find.EACH_REWORDING", 1)
    index.add(filing(), chunks_of(bold("A"), plain("staff count"), bold("B"), plain("associates"),
                                  table([("staff", 1), ("9", 1)])))

    def found(rewordings, scores):
        def rate(question, passages):
            assert question == "staff"  # judged against what was asked, not the rewording
            return sorted(((scores[p.text], p) for p in passages), key=lambda pair: -pair[0])
        return [p.text for _, p in find(index, "staff", "NVDA", "2026-12-18",
                                        lambda question: rewordings, rate)]

    scores = {"Table: associates\nstaff: 9": -1.0, "staff count": 1.0, "associates": 2.0}
    assert found([], scores) == ["staff count"]
    assert found(["associates", "staff"], scores) == ["associates", "staff count"]
    assert found(["associates"], dict.fromkeys(scores, 0.0)) == []


def test_tables_and_text_are_searched_apart(index):
    index.add(filing(), chunks_of(plain("Inventory is high."), table([("Inventory", 1), ("9", 1)])))
    for mode in ("keyword", "semantic", "hybrid"):
        assert [[p.text for p in index.search("inventory", "NVDA", "2026-12-18", mode, kind=kind)]
                for kind in ("text", "table")] == [["Inventory is high."], ["Table:\nInventory: 9"]]


def test_the_newest_filing_is_read_whole_and_in_order():
    index = FilingIndex(":memory:", embed, lambda q: embed([q])[0])
    page = chunks_of(bold("Item 1. Business"), plain("First."), bold("Risks"), plain("Second."))
    index.add(filing("0001", "2025-02-25"), page)
    index.add(filing("0002", "2026-02-25"), page)
    index.add(filing("0003", "2027-02-25"), page)
    whole = index.whole_filing("NVDA", "2026-12-18")
    assert {p.accession for p in whole} == {"0002"} and len(whole) == len(page)
    with pytest.raises(LookupError):
        index.whole_filing("WMT", "2026-12-18")


def test_full_read_covers_every_part_and_rereads_an_incomplete_reply():
    index = FilingIndex(":memory:", embed, lambda q: embed([q])[0])
    index.add(filing(), chunks_of(bold("Item 1. Business"), plain("First."), bold("Risks"),
                                  plain("Second.")))
    passages = index.whole_filing("NVDA", "2026-12-18")
    assert [p for part in parts(passages, 1) for p in part] == passages
    calls = []

    def ask(system, prompt, schema):
        calls.append(prompt)
        ids = [f"P{p.id}" for p in passages] if len(calls) > 1 else ["P999"]
        return {"found": [{"id": "Q1", "passages": ids}]}
    assert full_read(ask, passages, {"Q1": "What?"}) == {"Q1": [p.id for p in passages]}
    assert len(calls) == 2
    with pytest.raises(RuntimeError):
        full_read(lambda *_: {"found": []}, passages, {"Q1": "What?"})


def test_annual_and_quarterly_reports_are_searched_apart(index):
    def add(accession, form, filed):
        index.add(replace(filing(accession, filed), form=form), chunks_of(plain(f"Sales {accession}.")))

    def newest(report, as_of="2026-12-18"):
        return [p.accession for p in index.search("sales", "NVDA", as_of, report=report)]

    add("old-quarter", "10-Q", "2025-11-19")
    add("year", "10-K", "2026-02-25")
    assert newest("quarterly") == []  # older than the annual report, so it adds nothing
    add("quarter", "10-Q", "2026-12-09")
    assert newest("annual") == ["year"] and newest("quarterly") == ["quarter"]
    assert newest("quarterly", "2026-12-01") == []
    assert index.has("quarter") and not index.has("other")
