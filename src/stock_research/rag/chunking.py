"""Turn a filing's HTML into passages that keep their section, heading and page."""

from __future__ import annotations

import re
import warnings
from dataclasses import dataclass, replace

from bs4 import BeautifulSoup, Tag, XMLParsedAsHTMLWarning

from .tables import table_lines

MAX_CHARS = 1200
RUNNING_HEADER_PAGES = 5
TABLE_MARK = "Table:"  # first word of every passage made from a table
MAX_LABEL = 120
MAX_HEADING = 500  # risk-factor headings are full sentences

_ITEM = re.compile(r"Item\s+(\d{1,2}[A-K]?)\.\s*(.*)", re.IGNORECASE)
_NAVIGATION = {"Table of Contents", "(Continued)"}
_WEIGHT = re.compile(r"font-weight:\s*(\d+|bold)")
_PAGE_NUMBER = re.compile(r"(?:F\s*-\s*)?\d+")
_PAGE_HEIGHT = re.compile(r"(?<![\w-])height:\s*\d{3,}(?:\.\d+)?pt")
_TOP = re.compile(r"(?<![\w-])top:\s*(-?[\d.]+)pt")
_FONT_SIZE = re.compile(r"font-size:\s*([\d.]+)pt")
_PARAGRAPH_GAP = 1.5  # in font sizes; lines of one paragraph sit about 1.0 to 1.2 apart
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z“•])")


@dataclass(frozen=True)
class Block:
    text: str
    page: int
    heading: bool
    table: bool = False  # one row per line


@dataclass(frozen=True)
class Chunk:
    item: str  # "1A"; "" before the first item
    heading: str
    page_start: int
    page_end: int
    text: str


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _is_bold(element: Tag) -> bool:
    """Whether all the text is bold, taking each piece's weight from its nearest styled span."""
    # Numbering such as "13." is often left plain in front of a bold title.
    pieces = [t for t in element.find_all(string=True) if any(c.isalpha() for c in t)]
    for piece in pieces:
        found = (_WEIGHT.search(str(s.get("style", ""))) for s in piece.find_parents("span"))
        weight = next((w[1] for w in found if w), "400")
        if weight != "bold" and int(weight) < 600:
            return False
    return bool(pieces)


def read_blocks(html: bytes | str) -> list[Block]:
    """Paragraphs, headings and tables in reading order, without page numbers or navigation."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", XMLParsedAsHTMLWarning)
        soup = BeautifulSoup(html, "lxml")
    for hidden in soup.find_all("ix:header"):
        hidden.decompose()

    pages = [e for e in soup.body.find_all("div", recursive=False)
             if _PAGE_HEIGHT.search(str(e.get("style", "")))] if soup.body else []
    found = _positioned_blocks(pages) if pages else _flowing_blocks(soup)
    return _without_running_headers(_rejoin_across_pages(found))


def _is_noise(text: str) -> bool:
    return not text or bool(_PAGE_NUMBER.fullmatch(text)) or text in _NAVIGATION


def _flowing_blocks(soup: BeautifulSoup) -> list[Block]:
    """Ordinary filings: one element per paragraph."""
    blocks: list[Block] = []
    page = 1
    for element in soup.find_all(["div", "p", "hr", "table"]):
        if element.name == "hr":
            if "page-break" in str(element.get("style", "")):
                page += 1
            continue
        if element.name == "table":
            # Some filings lay out an item's title as a table with a single filled row.
            rows = [t for r in element.find_all("tr") if (t := normalize(r.get_text(" ")))]
            if len(rows) == 1 and len(rows[0]) <= MAX_HEADING and _ITEM.match(rows[0]):
                blocks.append(Block(rows[0], page, True))
            elif lines := table_lines(element):
                blocks.append(Block("\n".join(lines), page, False, table=True))
            continue
        if element.find_parent("table") or element.find(["div", "p", "table"]):
            continue
        text = normalize(element.get_text())
        if not _is_noise(text):
            blocks.append(Block(text, page, len(text) <= MAX_HEADING and _is_bold(element)))
    return blocks


def _top(element: Tag, page: Tag) -> float:
    """Distance from the top of the page, adding up the offsets of the enclosing boxes."""
    top = 0.0
    for outer in (element, *element.parents):
        if outer is page:
            break
        offset = _TOP.search(str(outer.get("style", "")))
        top += float(offset[1]) if offset else 0.0
    return top


def _positioned_blocks(pages: list[Tag]) -> list[Block]:
    """Filings converted from PDF: one element per printed line, placed by coordinates.

    Lines become a paragraph when they are close together and equally bold.
    """
    blocks: list[Block] = []
    for number, page in enumerate(pages, start=1):
        lines: list[tuple[float, float, bool, str]] = []  # top, font size, bold, text
        placed: list[tuple[float, Block]] = []
        for element in page.find_all("table"):
            if rows := table_lines(element):
                placed.append((_top(element, page),
                               Block("\n".join(rows), number, False, table=True)))
        for element in page.find_all("div"):
            if element.find_parent("table") or element.find(["div", "table"]):
                continue
            text = normalize(element.get_text())
            if _is_noise(text):
                continue
            top = _top(element, page)
            sizes = [float(m[1]) for span in element.find_all("span")
                     if (m := _FONT_SIZE.search(str(span.get("style", ""))))]
            lines.append((top, max(sizes, default=10.0), _is_bold(element), text))
        lines.sort(key=lambda line: line[0])
        previous = None
        for top, size, is_bold, text in lines:
            if previous and is_bold == previous[2] and top - previous[0] <= _PARAGRAPH_GAP * size:
                start, block = placed[-1]
                placed[-1] = (start, Block(f"{block.text} {text}", number, is_bold))
            else:
                placed.append((top, Block(text, number, is_bold)))
            previous = (top, size, is_bold)
        blocks += [block for _, block in sorted(placed, key=lambda pair: pair[0])]
    return [replace(b, heading=b.heading and len(b.text) <= MAX_HEADING) for b in blocks]


def _rejoin_across_pages(found: list[Block]) -> list[Block]:
    """A paragraph cut by a page break continues in lower case on the next page."""
    blocks: list[Block] = []
    last = -1  # the latest block that is not a table; a table may sit inside a paragraph
    for block in found:
        if block.table:
            blocks.append(block)
            continue
        previous = blocks[last] if last >= 0 else None
        if (previous and not previous.heading and not block.heading and previous.page != block.page
                and block.text[0].islower() and previous.text[-1] not in ".!?:;"):
            blocks[last] = Block(f"{previous.text} {block.text}", previous.page, False)
        else:
            blocks.append(block)
            last = len(blocks) - 1
    return blocks


def _without_running_headers(blocks: list[Block]) -> list[Block]:
    """Drop titles repeated across pages; they would replace the real heading of what follows."""
    pages: dict[str, set[int]] = {}
    for block in blocks:
        if block.heading:
            pages.setdefault(block.text, set()).add(block.page)
    return [b for b in blocks if not (b.heading and len(pages[b.text]) >= RUNNING_HEADER_PAGES)]


def _split_long(text: str, limit: int) -> list[str]:
    parts: list[str] = []
    for sentence in _SENTENCE_END.split(text):
        if parts and len(parts[-1]) + len(sentence) + 1 <= limit:
            parts[-1] += " " + sentence
        else:
            parts.append(sentence)
    return parts


def _split_table(lines: str, caption: str, limit: int) -> list[str]:
    """Parts that each repeat the caption, the units and the section their rows belong to."""
    parts: list[str] = []
    units, section, current = "", "", []

    def flush() -> None:
        if current:
            parts.append("\n".join(current))
            current.clear()

    for line in lines.split("\n"):
        if line.startswith("(") and line.endswith(")") and ": " not in line:
            units = line
        elif ": " not in line:
            section = line
        for piece in _split_long(line, limit):
            if current and sum(len(t) + 1 for t in current) + len(piece) > limit:
                flush()
            if not current:
                opening = [f"{TABLE_MARK} {caption}".rstrip(), units, section]
                current += [t for t in opening if t and t != piece]
            current.append(piece)
    flush()
    return parts


def chunk_blocks(blocks: list[Block], max_chars: int = MAX_CHARS) -> list[Chunk]:
    """Join neighbouring paragraphs under one heading, never across headings or items."""
    chunks: list[Chunk] = []
    item, heading = "", ""
    pending: list[tuple[str, int]] = []
    introduction = ""

    def flush() -> None:
        if pending:
            chunks.append(Chunk(item, heading, pending[0][1], pending[-1][1],
                                "\n".join(text for text, _ in pending)))
            pending.clear()

    for block in blocks:
        if block.heading:
            flush()
            match = _ITEM.match(block.text)
            if match:
                item = match[1].upper()
            heading = match[2] if match else block.text
            introduction = ""
            continue
        if block.table:
            chunks += [Chunk(item, heading, block.page, block.page, part)
                       for part in _split_table(block.text, introduction, max_chars)]
            continue
        # "The following table shows ...:" names the table better than its heading does.
        # So does a short label such as "International Segment  Years ended January 31,".
        last = _SENTENCE_END.split(block.text)[-1]
        is_label = len(block.text) <= MAX_LABEL and block.text[-1] not in ".!?;"
        introduction = last if last.endswith(":") or is_label else ""
        for part in _split_long(block.text, max_chars):
            if pending and sum(len(t) + 1 for t, _ in pending) + len(part) > max_chars:
                flush()
            pending.append((part, block.page))
    flush()
    return chunks
