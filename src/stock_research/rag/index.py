"""One SQLite file holding passages, a keyword index and embeddings, with three searches."""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, fields
from pathlib import Path

import numpy as np

from .chunking import TABLE_MARK, Chunk, normalize
from .edgar import Filing

Embed = Callable[[list[str]], np.ndarray]
EmbedQuery = Callable[[str], np.ndarray]

# Reciprocal rank fusion's usual constant; not tuned on our questions.
_RRF_K = 60
_CANDIDATES = 50
_STOPWORD_LIST = """
a an and any are as at be been by can could did do does for from had has have how if in into
is it its may of on or our should that the their them there these this those to was we were
what when where which who why will with would company
"""
_STOPWORDS = frozenset(_STOPWORD_LIST.split())

_KINDS = {"any": "1", "table": f"c.text LIKE '{TABLE_MARK}%'",
          "text": f"c.text NOT LIKE '{TABLE_MARK}%'"}

# A yearly report is replaced only by the next one; a quarterly report adds to it.
_FORMS = {"annual": ("10-K", "20-F"), "quarterly": ("10-Q",)}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS chunks (
    id INTEGER PRIMARY KEY, ticker TEXT, form TEXT, accession TEXT, filed TEXT, period TEXT,
    url TEXT, item TEXT, heading TEXT, page_start INTEGER, page_end INTEGER, text TEXT,
    embedding BLOB);
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(heading, text, tokenize='porter');
"""


@dataclass(frozen=True)
class Passage:
    id: int
    ticker: str
    form: str
    accession: str
    filed: str
    period: str
    url: str
    item: str
    heading: str
    page_start: int
    page_end: int
    text: str


_COLUMNS = ", ".join(f.name for f in fields(Passage))


class FilingIndex:
    def __init__(self, path: Path | str, embed: Embed, embed_query: EmbedQuery) -> None:
        self._db = sqlite3.connect(path)
        self._db.executescript(_SCHEMA)
        self._embed = embed
        self._embed_query = embed_query

    def add(self, filing: Filing, chunks: list[Chunk]) -> None:
        """Index a filing, replacing an earlier copy of the same filing."""
        vectors = self._embed([f"{c.heading}\n{c.text}" for c in chunks])
        with self._db:
            old = self._db.execute("SELECT id FROM chunks WHERE accession = ?",
                                   (filing.accession,)).fetchall()
            self._db.executemany("DELETE FROM chunks_fts WHERE rowid = ?", old)
            self._db.execute("DELETE FROM chunks WHERE accession = ?", (filing.accession,))
            for chunk, vector in zip(chunks, vectors, strict=True):
                row = self._db.execute(
                    "INSERT INTO chunks (ticker, form, accession, filed, period, url, item, "
                    "heading, page_start, page_end, text, embedding) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (filing.ticker, filing.form, filing.accession, filing.filed, filing.period,
                     filing.url, chunk.item, chunk.heading, chunk.page_start, chunk.page_end,
                     chunk.text, vector.astype(np.float32).tobytes()))
                self._db.execute("INSERT INTO chunks_fts (rowid, heading, text) VALUES (?, ?, ?)",
                                 (row.lastrowid, chunk.heading, chunk.text))

    def has(self, accession: str) -> bool:
        return self._db.execute("SELECT 1 FROM chunks WHERE accession = ? LIMIT 1",
                                (accession,)).fetchone() is not None

    def newest(self, ticker: str, as_of: str, report: str = "annual") -> str | None:
        """Accession number of the newest report public on ``as_of``.

        A quarterly report older than the yearly one has nothing to add, so it does not count.
        """
        def last(forms: tuple[str, ...]) -> tuple[str, str] | None:
            marks = ", ".join("?" * len(forms))
            return self._db.execute(
                f"SELECT filed, accession FROM chunks WHERE ticker = ? AND filed <= ? AND form IN "
                f"({marks}) ORDER BY filed DESC, accession DESC LIMIT 1",
                (ticker, as_of, *forms)).fetchone()

        found = last(_FORMS[report])
        if found and report == "quarterly":
            annual = last(_FORMS["annual"])
            if annual and annual[0] >= found[0]:
                return None
        return found[1] if found else None

    def _keyword_ids(self, question: str, accession: str, kind: str) -> list[int]:
        words = [w for w in re.findall(r"[a-z0-9]+", question.lower()) if w not in _STOPWORDS]
        if not words:
            return []
        match = " OR ".join(f'"{w}"' for w in dict.fromkeys(words))
        rows = self._db.execute(
            "SELECT c.id FROM chunks_fts JOIN chunks c ON c.id = chunks_fts.rowid "
            f"WHERE chunks_fts MATCH ? AND c.accession = ? AND {_KINDS[kind]} "
            "ORDER BY bm25(chunks_fts), c.id LIMIT ?", (match, accession, _CANDIDATES))
        return [row[0] for row in rows]

    def _semantic_ids(self, question: str, accession: str, kind: str) -> list[int]:
        rows = self._db.execute("SELECT id, embedding FROM chunks c WHERE accession = ? "
                                f"AND {_KINDS[kind]}", (accession,)).fetchall()
        if not rows:
            return []
        matrix = np.vstack([np.frombuffer(r[1], dtype=np.float32) for r in rows])
        order = np.argsort(-(matrix @ self._embed_query(question)), kind="stable")[:_CANDIDATES]
        return [rows[i][0] for i in order]

    def search(self, question: str, ticker: str, as_of: str, mode: str = "semantic",
               limit: int = 5, kind: str = "any", report: str = "annual") -> list[Passage]:
        """Best passages from the newest "annual" or "quarterly" report public on ``as_of``.

        ``kind`` limits them to "text" or "table", so that one cannot crowd out the other.
        """
        accession = self.newest(ticker, as_of, report)
        if accession is None:
            return []
        if mode == "keyword":
            ids = self._keyword_ids(question, accession, kind)
        elif mode == "semantic":
            ids = self._semantic_ids(question, accession, kind)
        elif mode == "hybrid":
            scores: dict[int, float] = {}
            for ranking in (self._keyword_ids(question, accession, kind),
                            self._semantic_ids(question, accession, kind)):
                for rank, chunk_id in enumerate(ranking, start=1):
                    scores[chunk_id] = scores.get(chunk_id, 0.0) + 1 / (_RRF_K + rank)
            ids = sorted(scores, key=lambda i: (-scores[i], i))
        else:
            raise ValueError(f"unknown search mode: {mode}")
        return [self.get(i) for i in ids[:limit]]

    def whole_filing(self, ticker: str, as_of: str, report: str = "annual") -> list[Passage]:
        """Every passage of the newest such report public on ``as_of``, in reading order."""
        rows = self._db.execute("SELECT id FROM chunks WHERE accession = ? ORDER BY page_start, id",
                                (self.newest(ticker, as_of, report),)).fetchall()
        if not rows:
            raise LookupError(f"no {report} report of {ticker} is indexed for {as_of}")
        return [self.get(row[0]) for row in rows]

    def get(self, chunk_id: int) -> Passage:
        row = self._db.execute(f"SELECT {_COLUMNS} FROM chunks WHERE id = ?",
                               (chunk_id,)).fetchone()
        if row is None:
            raise LookupError(f"no passage {chunk_id}")
        return Passage(*row)

    def quote_is_verbatim(self, chunk_id: int, quote: str) -> bool:
        """Whether ``quote`` appears word for word in the passage it cites."""
        wanted = normalize(quote)
        return bool(wanted) and wanted in normalize(self.get(chunk_id).text)
