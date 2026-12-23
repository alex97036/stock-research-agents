"""Find every passage that may answer a precise question, or report that none was found.

Finding is all this does: what the passages mean is left to the experts who asked.
"""

from __future__ import annotations

import json
from collections.abc import Callable

from .index import FilingIndex, Passage
from .rerank import chat, rerank

OWN_WORDING = 20  # text candidates from the question as asked
EACH_REWORDING = 10
TABLES = 10  # searched apart from text: sharing one list lost text passages that held answers
_PROMPT = """Rewrite this question about a company in two different ways, using the wording and \
terms that a company's annual report would use. Keep the meaning exactly the same. Do not answer \
it and do not add facts.

Question: {question}"""
_TWO_STRINGS = {"type": "object", "required": ["rewritten"], "properties": {"rewritten": {
    "type": "array", "items": {"type": "string"}, "minItems": 2, "maxItems": 2}}}


def reword(question: str) -> list[str]:
    answer = chat(_PROMPT.format(question=question), format=_TWO_STRINGS,
                  options={"temperature": 0, "num_predict": 300, "num_ctx": 4096})
    return json.loads(answer["message"]["content"])["rewritten"]


def candidates(index: FilingIndex, question: str, rewordings: list[str], ticker: str,
               as_of: str, report: str = "annual") -> list[Passage]:
    """Passages found by any wording, each once, those of the original question first."""
    found = index.search(question, ticker, as_of, limit=OWN_WORDING, kind="text", report=report)
    for wording in rewordings:
        found += index.search(wording, ticker, as_of, limit=EACH_REWORDING, kind="text",
                              report=report)
    found += index.search(question, ticker, as_of, limit=TABLES, kind="table", report=report)
    return list({p.id: p for p in found}.values())


def keep(scored: list[tuple[float, Passage]]) -> list[tuple[float, Passage]]:
    """Those the model says contain an answer; an empty list means "not found"."""
    return [pair for pair in scored if pair[0] > 0]


def find(index: FilingIndex, question: str, ticker: str, as_of: str,
         reword: Callable[[str], list[str]] = lambda question: [],
         rerank: Callable[[str, list[Passage]], list[tuple[float, Passage]]] = rerank,
         report: str = "annual") -> list[tuple[float, Passage]]:
    passages = candidates(index, question, reword(question), ticker, as_of, report)
    return keep(rerank(question, passages))
