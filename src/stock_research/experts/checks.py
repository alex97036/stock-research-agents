"""Checks a program can make on what an expert writes.

They show that figures and quotations exist. They cannot show that a quotation was understood.
"""

from __future__ import annotations

import re

from ..rag.chunking import normalize
from .facts import FactSheet, fill, references

_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
# Names rather than figures: our own ids, form names, years or quarters, and the two yearly
# returns every valuation is made for.
_NAMES = re.compile(r"\{[^{}]*\}|\b1[05]%|\b(?:10-[KQ]|20-F|Q\d+)\b|(?:19|20)\d{2}(?!\d|,\d|\.\d)")


def loose_numbers(text: str, quotes: list[str]) -> list[str]:
    """Numbers written by hand that no quotation contains."""
    known = {n.replace(",", "") for q in quotes for n in _NUMBER.findall(q)}
    return [n for n in _NUMBER.findall(_NAMES.sub(" ", text)) if n.replace(",", "") not in known]


def check_text(text: str, sheet: FactSheet, quotes: list[str]) -> list[str]:
    problems = [f"{{{id}@{year}}} does not exist" for id, year in references(text)
                if id not in sheet.facts or year not in sheet.facts[id].values]
    if not problems and re.search(r"[{}]", fill(text, sheet)):
        problems.append("a reference in braces must be to a figure; cite answers in answer_ids")
    if re.search(r"\}\s*\{|[。；.;]\s*\{[A-Z]+\d+@\d{4}\}\s*$", text):
        problems.append("figures are listed after the sentence; put each reference inside the "
                        "sentence where its number belongs, such as 低於最低值 {S18@2026}")
    if re.search(r"\}\s*[、,，]\s*\{", text):
        problems.append("two figures stand side by side; say which year or company each belongs to, "
                        "such as 由 2017 年的 … 增至 2026 年的 …")
    return problems + [f"number {n} is neither a reference nor in a cited quotation"
                       for n in loose_numbers(text, quotes)]


def check_answer(answer: dict, passages: dict[str, str]) -> list[str]:
    """``passages`` are those this question was given, by id such as "P12"."""
    problems = []
    for quote in answer["quotes"]:
        if quote["passage"] not in passages:
            problems.append(f"{quote['passage']} was not given for this question")
        elif not normalize(quote["quote"]):
            problems.append("a quotation is empty")
        elif normalize(quote["quote"]) not in normalize(passages[quote["passage"]]):
            problems.append(f"not word for word in {quote['passage']}: {quote['quote'][:80]}")
    if answer["answer"] != "not_stated" and not answer["quotes"]:
        problems.append("an answer other than not_stated needs a quotation")
    problems += [f"number {n} is not in a quotation" for n in
                 loose_numbers(answer["finding"], [q["quote"] for q in answer["quotes"]])]
    return problems
