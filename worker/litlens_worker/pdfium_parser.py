"""The fallback parser: PDFium's text layer plus layout rules. No models, so it always runs.

It is plainer than Docling: it finds no tables (their cells read as ordinary lines), and its
headings come from type size, numbering and a short list of usual names. It is used when Docling
fails on a paper, on a paper's last attempt, and where Docling is not installed (CI).
"""

# pypdfium2 is only partly typed.
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false
# pyright: reportUnknownArgumentType=false, reportMissingTypeStubs=false

from __future__ import annotations

import ctypes
import importlib.metadata
import re
import statistics
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

import pypdfium2.raw as pdfium_c

from litlens_core.document import Block, BlockKind, Box, ParsedDocument, Progress, clean
from litlens_worker.headings import assign_sections, is_numbered, metadata_from
from litlens_worker.preflight import open_pdf

#: The top and bottom of a page where running headers and page numbers live.
MARGIN = 0.08

_PAGE_NUMBER = re.compile(r"^(?:page\s+)?(?:\d{1,4}|[ivxl]{1,6})(?:\s*(?:of|/)\s*\d{1,4})?$", re.I)
_CAPTION = re.compile(r"^(?:fig(?:ure|\.)?|table|algorithm)\s*\d+\s*[:.|]", re.IGNORECASE)
# A heading has a real word in it; table cells and figure labels in large type ("CR", "100 - SK")
# usually do not.
_WORD = re.compile(r"[A-Za-z]{4,}")
_KNOWN_HEADING = re.compile(
    r"^(?:abstract|introduction|references|bibliography|conclusions?|acknowledge?ments?)$", re.I
)


@dataclass(frozen=True)
class Line:
    text: str
    page: int
    #: Fractions of the page, origin top left.
    x0: float
    y0: float
    x1: float
    y1: float
    #: Type size in points.
    size: float

    @property
    def box(self) -> Box:
        return Box(self.page, self.x0, self.y0, self.x1, self.y1)


def _unit(value: float) -> float:
    return round(min(max(value, 0.0), 1.0), 4)


def page_lines(page: object, number: int) -> list[Line]:
    """The page's text as lines, each with its rectangle and type size."""
    width, height = page.get_size()  # type: ignore[attr-defined]
    textpage = page.get_textpage()  # type: ignore[attr-defined]
    total = textpage.count_chars()
    lines: list[Line] = []
    text: list[str] = []
    lefts: list[float] = []
    rights: list[float] = []
    tops: list[float] = []
    bottoms: list[float] = []
    sizes: list[float] = []

    def end_line(hyphenated: bool = False) -> None:
        joined = clean("".join(text))
        if joined and lefts:
            lines.append(
                Line(
                    # A trailing "\x00-" marks a word PDFium saw hyphenated across lines.
                    joined + ("­" if hyphenated else ""),
                    number,
                    _unit(min(lefts) / width),
                    _unit(1 - max(tops) / height),
                    _unit(max(rights) / width),
                    _unit(1 - min(bottoms) / height),
                    round(statistics.median(sizes), 1) if sizes else 0.0,
                )
            )
        for held in (text, lefts, rights, tops, bottoms, sizes):
            held.clear()

    box = [ctypes.c_double() for _ in range(4)]
    for index in range(total):
        code = pdfium_c.FPDFText_GetUnicode(textpage.raw, index)
        if code in (0x0A, 0x0D):
            end_line()
            continue
        if code in (0x02, 0xFFFE):  # PDFium's mark for a line-end hyphen
            end_line(hyphenated=True)
            continue
        if code > 0x10FFFF:
            continue
        character = chr(code)
        text.append(character)
        if character.isspace():
            continue
        left, right, bottom, top = box
        if pdfium_c.FPDFText_GetCharBox(textpage.raw, index, left, right, bottom, top):
            lefts.append(left.value)
            rights.append(right.value)
            bottoms.append(bottom.value)
            tops.append(top.value)
            sizes.append(pdfium_c.FPDFText_GetFontSize(textpage.raw, index))
    end_line()
    textpage.close()
    return lines


def _normal(text: str) -> str:
    return re.sub(r"\d+", "#", text.lower())


def headers_and_footers(lines: Sequence[Line], page_count: int) -> set[int]:
    """Indexes of lines that are page furniture: page numbers, running heads, and text printed
    sideways in the margin (arXiv's stamp)."""
    margin = [i for i, line in enumerate(lines) if line.y1 <= MARGIN or line.y0 >= 1 - MARGIN]
    repeats = Counter(_normal(lines[i].text) for i in margin)
    enough = max(3, (page_count + 1) // 2)
    furniture = {
        i
        for i in margin
        if _PAGE_NUMBER.match(lines[i].text) or repeats[_normal(lines[i].text)] >= enough
    }
    furniture.update(
        i
        for i, line in enumerate(lines)
        if (line.x1 <= 0.1 or line.x0 >= 0.95) and (line.y1 - line.y0) > 3 * (line.x1 - line.x0)
    )
    return furniture


def line_kind(line: Line, body_size: float) -> BlockKind:
    text = line.text
    if _CAPTION.match(text):
        return "caption"
    if len(text) > 100 or text.endswith((".", ",", ";")):
        return "body"
    if _KNOWN_HEADING.match(text):
        return "heading"
    if _WORD.search(text) and (text[0].isupper() or text[0].isdigit()):
        if line.size >= body_size * 1.12 and len(text.split()) <= 14:
            return "heading"
        if is_numbered(text) and line.size >= body_size * 1.04 and len(text.split()) <= 12:
            return "heading"
    return "body"


def _continues(last: Line, line: Line, kind: BlockKind, block_kind: BlockKind) -> bool:
    """Whether `line` carries on the block that ends with `last`."""
    if line.page != last.page or abs(line.size - last.size) > 1.0:
        return False
    height = max(last.y1 - last.y0, 0.005)
    gap = line.y0 - last.y1
    close = -height <= gap <= height * 0.9
    if block_kind == "caption":
        return close and kind == "body"
    return close and kind == block_kind


def join_lines(texts: Sequence[str]) -> str:
    out = ""
    for text in texts:
        if out.endswith("­") or (out.endswith("-") and text[:1].islower()):
            out = out[:-1] + text
        else:
            out = f"{out} {text}" if out else text
    return out.replace("­", "")


def blocks_from(lines: Sequence[Line], page_count: int) -> list[Block]:
    """Lines grouped into headings, paragraphs, captions and page furniture."""
    furniture = headers_and_footers(lines, page_count)
    sizes: Counter[float] = Counter()
    for line in lines:
        sizes[line.size] += len(line.text)
    body_size = sizes.most_common(1)[0][0] if sizes else 10.0

    groups: list[tuple[BlockKind, list[Line]]] = []
    for i, line in enumerate(lines):
        if i in furniture:
            groups.append(("header_footer", [line]))
            continue
        kind = line_kind(line, body_size)
        if groups and groups[-1][0] != "header_footer":
            block_kind, held = groups[-1]
            if _continues(held[-1], line, kind, block_kind):
                held.append(line)
                continue
        groups.append((kind, [line]))
    return [
        Block(
            kind, join_lines([line.text for line in held]), tuple(line.box for line in held), None
        )
        for kind, held in groups
    ]


class PdfiumParser:
    def parse(self, data: bytes, page_count: int, on_progress: Progress) -> ParsedDocument:
        document = open_pdf(data)
        try:
            lines: list[Line] = []
            for index in range(page_count):
                lines.extend(page_lines(document[index], index + 1))
                on_progress((index + 1) / page_count)
        finally:
            document.close()
        blocks, _ = assign_sections(blocks_from(lines, page_count))
        return ParsedDocument(
            blocks=blocks,
            page_count=page_count,
            # This parser's idea of a heading is too rough to name a title from.
            metadata=metadata_from(blocks, None),
            parser=f"pypdfium2 {importlib.metadata.version('pypdfium2')}",
        )
