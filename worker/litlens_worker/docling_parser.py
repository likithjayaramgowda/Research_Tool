"""The first-choice parser: Docling (layout model and table structure, no OCR).

Docling and PyTorch are heavy and live only here (the bundle guard enforces it). They are an
optional extra, so they are imported by name when first needed: everything else in the worker,
and CI, runs without them.
"""

# Docling is imported by name and only in the worker image, so its objects are untyped here.
# ruff: noqa: ANN401

from __future__ import annotations

import importlib
import importlib.metadata
import importlib.util
import io
from collections.abc import Iterable
from typing import Any

from litlens_core.document import Block, BlockKind, Box, ParsedDocument, Progress, clean
from litlens_worker.headings import assign_sections, metadata_from

#: Pages converted per call, so progress moves during a long paper.
PAGES_PER_STEP = 5

_KINDS: dict[str, BlockKind] = {
    "title": "heading",
    "section_header": "heading",
    "table": "table",
    "document_index": "table",
    "caption": "caption",
    "page_header": "header_footer",
    "page_footer": "header_footer",
}


def available() -> bool:
    return importlib.util.find_spec("docling") is not None


def kind_of(label: str) -> BlockKind:
    """Docling's label as one of our kinds. Text, list items, footnotes and the rest are body."""
    return _KINDS.get(label, "body")


def table_text(rows: Iterable[Iterable[str]]) -> str:
    """A table as one line a row, cells separated by " | ".

    Not Docling's Markdown: its `|-----|` ruler lines would cost the embedder a token a dash.
    A cell spanning several columns is repeated by Docling's grid, so repeats are collapsed.
    """
    lines: list[str] = []
    for row in rows:
        cells: list[str] = []
        for cell in (clean(value) for value in row):
            if not cells or cell != cells[-1]:
                cells.append(cell)
        if any(cells):
            lines.append(" | ".join(cells))
    return "\n".join(lines)


def _boxes(item: Any, document: Any) -> tuple[Box, ...]:
    boxes: list[Box] = []
    for place in getattr(item, "prov", []):
        page = document.pages[place.page_no]
        width, height = float(page.size.width), float(page.size.height)
        box = place.bbox.to_top_left_origin(page_height=height)
        boxes.append(
            Box(
                page=int(place.page_no),
                x0=_fraction(box.l, width),
                y0=_fraction(box.t, height),
                x1=_fraction(box.r, width),
                y1=_fraction(box.b, height),
            )
        )
    return tuple(boxes)


def _fraction(value: float, whole: float) -> float:
    return round(min(max(float(value) / whole, 0.0), 1.0), 4)


def blocks_of(document: Any, layers: Any) -> list[Block]:
    """The converted document's items as blocks, in reading order, sections not yet assigned."""
    blocks: list[Block] = []
    for item, _level in document.iterate_items(included_content_layers=layers):
        label = str(item.label.value)
        if label in ("table", "document_index"):
            text = table_text([[cell.text for cell in row] for row in item.data.grid])
        else:
            text = clean(str(getattr(item, "text", "") or ""))
        boxes = _boxes(item, document)
        if text and boxes:
            blocks.append(Block(kind_of(label), text, boxes, None))
    return blocks


class DoclingParser:
    """Loads the models once and keeps them for the life of the process."""

    def __init__(self, artifacts_path: str | None = None) -> None:
        """`artifacts_path`: a folder of pre-downloaded models (the Modal image has one)."""
        self._artifacts_path = artifacts_path
        self._converter: Any = None

    def _load(self) -> Any:
        if self._converter is None:
            converter = importlib.import_module("docling.document_converter")
            models = importlib.import_module("docling.datamodel.base_models")
            options = importlib.import_module("docling.datamodel.pipeline_options")
            pdf_options = options.PdfPipelineOptions(
                artifacts_path=self._artifacts_path, do_ocr=False, do_table_structure=True
            )
            self._converter = converter.DocumentConverter(
                allowed_formats=[models.InputFormat.PDF],
                format_options={
                    models.InputFormat.PDF: converter.PdfFormatOption(pipeline_options=pdf_options)
                },
            )
        return self._converter

    def parse(self, data: bytes, page_count: int, on_progress: Progress) -> ParsedDocument:
        converter = self._load()
        models = importlib.import_module("docling.datamodel.base_models")
        layer = importlib.import_module("docling_core.types.doc").ContentLayer
        blocks: list[Block] = []
        for first in range(1, page_count + 1, PAGES_PER_STEP):
            last = min(first + PAGES_PER_STEP - 1, page_count)
            result = converter.convert(
                models.DocumentStream(name="paper.pdf", stream=io.BytesIO(data)),
                page_range=(first, last),
            )
            status = str(result.status.value)
            if status != "success":
                # "partial_success" means pages are missing; the fallback parser gets a turn.
                raise RuntimeError(f"docling finished with {status} on pages {first}-{last}")
            blocks.extend(blocks_of(result.document, {layer.BODY, layer.FURNITURE}))
            on_progress(last / page_count)
        sectioned, title = assign_sections(blocks)
        return ParsedDocument(
            blocks=sectioned,
            page_count=page_count,
            metadata=metadata_from(sectioned, title),
            parser=f"docling {importlib.metadata.version('docling')}",
        )
