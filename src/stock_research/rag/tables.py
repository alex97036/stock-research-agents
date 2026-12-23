"""Write a filing's table as lines of text that keep each value next to its row and column names."""

from __future__ import annotations

import re
from dataclasses import dataclass

from bs4 import Tag

_PREFIX = re.compile(r"(?:NT|US|HK)?\$|[€¥£(]|\(\$")
_SUFFIX = re.compile(r"[)%]+|\)\s*%")
_MONTH = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?"
_HEADERISH = re.compile(
    rf"(?:fiscal\s+)?(?:19|20)\d\d|{_MONTH}\s+\d{{1,2}},?(?:\s+\d{{4}})?|\([^)]*[A-Za-z][^)]*\)|(?:NT|US)\$|%"
    r"|notes?", re.IGNORECASE)
_NUMBER = re.compile(r"(?:(?:NT|US)?\$\s*)?\(?\s*(?:(?:NT|US)?\$\s*)?\d[\d,]*(?:\.\d+)?\s*\)?\s*%?")
_PROSE = 200  # characters; a cell this long is text, never a column name
_UNITS = re.compile(r"\(.*(?:million|thousand|billion|except|dollar).*\)", re.IGNORECASE)
_CONTENTS = re.compile(r"(?:Part\s+[IV]+|Item\s+\d+[A-K]?)\b", re.IGNORECASE)


@dataclass(frozen=True)
class Cell:
    start: int
    end: int
    text: str


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _rows(table: Tag) -> list[list[Cell]]:
    """Filled cells with the grid columns they cover, signs joined to their numbers."""
    rows: list[list[Cell]] = []
    taken: dict[int, set[int]] = {}  # columns covered from above by rowspan
    for number, row in enumerate(table.find_all("tr")):
        column, cells = 0, []
        for cell in row.find_all(["td", "th"], recursive=False):
            while column in taken.get(number, ()):
                column += 1
            width = int(cell.get("colspan") or 1)
            for below in range(1, int(cell.get("rowspan") or 1)):
                taken.setdefault(number + below, set()).update(range(column, column + width))
            text = _clean(cell.get_text())
            if text:
                cells.append(Cell(column, column + width, text))
            column += width
        joined: list[Cell] = []
        for cell in cells:
            last = joined[-1] if joined else None
            if last and (_PREFIX.fullmatch(last.text) or _SUFFIX.fullmatch(cell.text)) and (
                    cell.text[0].isdigit() or cell.text[0] in "(—-.)%"):
                joined[-1] = Cell(last.start, cell.end, last.text + cell.text)
            else:
                joined.append(cell)
        if joined:
            rows.append(joined)
    return rows


def _is_header(row: list[Cell], first: bool) -> bool:
    if any(len(c.text) >= _PROSE for c in row):
        return False
    label = row[0] if row[0].start == 0 else None
    others = row[1:] if label else row
    if any(_NUMBER.fullmatch(c.text) and not _HEADERISH.fullmatch(c.text) for c in others):
        return False
    if label is None:
        return first or all(_HEADERISH.fullmatch(c.text) for c in others)
    if not others:
        return first and bool(_HEADERISH.fullmatch(label.text))
    return first or all(_HEADERISH.fullmatch(c.text) for c in others)


def _names_columns(row: list[Cell], headers: list[list[Cell]]) -> bool:
    """A row such as "Region | Revenue | Share" below a row of dates that had no label."""
    return (bool(headers) and all(h and h[0].start > 0 for h in headers) and row[0].start == 0
            and len(row) > 1
            and all(re.search("[A-Za-z]", c.text) and not re.search(r"\d", c.text) for c in row[1:])
            and all(len(c.text) < _PROSE for c in row))


def _column_name(cell: Cell, headers: list[list[Cell]]) -> str:
    names = [h.text for row in headers for h in row
             if h.start < cell.end and cell.start < h.end]
    return " ".join(dict.fromkeys(names))


def table_lines(table: Tag) -> list[str]:
    """One line per row: ``label: column name value; column name value``.

    Empty for tables that only lay out a page, such as a table of contents.
    """
    rows = _rows(table)
    if not rows or sum(bool(_CONTENTS.match(r[0].text)) for r in rows) >= 2:
        return []
    lines: list[str] = []
    headers: list[list[Cell]] = []
    in_header, seen_data = True, False
    for row in rows:
        if _is_header(row, first=in_header and not seen_data and (
                not headers or row[0].start > 0 or _names_columns(row, headers))):
            if not in_header:
                headers = []
            in_header = True
            shared = {c.text for c in row}
            if len(shared) == 1 and _UNITS.fullmatch(row[0].text):
                lines.append(row[0].text)  # one unit for every column
                row = []
            elif row[0].start == 0 and row[0].text.startswith("("):
                lines.append(row[0].text)
                row = row[1:]
            if row:
                headers.append(row)
            continue
        in_header, seen_data = False, True
        label = row[0].text if row[0].start == 0 else ""
        values = row[1:] if label else row
        named = [f"{_column_name(c, headers)} {c.text}".strip() for c in values]
        lines.append(": ".join(filter(None, [label or "(no label)", "; ".join(named)])))
    return lines if seen_data else []
