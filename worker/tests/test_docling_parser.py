"""Our side of the Docling parser, against stand-ins: CI does not install Docling.

The real thing is run by worker/integration with `--extra parse` installed.
"""

import importlib
from types import SimpleNamespace
from typing import Any

import pytest

from litlens_core.document import Box
from litlens_worker import docling_parser
from litlens_worker.docling_parser import DoclingParser, blocks_of, kind_of, table_text


@pytest.mark.parametrize(
    ("label", "kind"),
    [
        ("section_header", "heading"),
        ("title", "heading"),
        ("table", "table"),
        ("caption", "caption"),
        ("page_header", "header_footer"),
        ("page_footer", "header_footer"),
        ("text", "body"),
        ("list_item", "body"),
        ("footnote", "body"),
        ("something_new", "body"),
    ],
)
def test_labels(label: str, kind: str) -> None:
    assert kind_of(label) == kind


def test_a_table_is_plain_rows() -> None:
    rows = [["Metric", "Score", "Score"], ["", "", ""], ["faith\x00fulness", "0.9", "0.8"]]
    assert table_text(rows) == "Metric | Score\nfaith fulness | 0.9 | 0.8"


class Corner:
    def __init__(self, left: float, top: float, right: float, bottom: float) -> None:
        self.l, self.t, self.r, self.b = left, top, right, bottom

    def to_top_left_origin(self, page_height: float) -> "Corner":
        return Corner(self.l, page_height - self.t, self.r, page_height - self.b)


def item(label: str, text: str, page: int = 1, **extra: Any) -> SimpleNamespace:
    place = SimpleNamespace(page_no=page, bbox=Corner(100, 780, 700, 700))
    return SimpleNamespace(label=SimpleNamespace(value=label), text=text, prov=[place], **extra)


class Document:
    pages = {
        1: SimpleNamespace(size=SimpleNamespace(width=1000, height=800)),
        2: SimpleNamespace(size=SimpleNamespace(width=1000, height=800)),
    }

    def __init__(self, items: list[SimpleNamespace]) -> None:
        self.items = items

    def iterate_items(self, included_content_layers: object) -> list[tuple[SimpleNamespace, int]]:
        return [(i, 1) for i in self.items]


def test_items_become_blocks_with_positions_from_the_top_left() -> None:
    cells = SimpleNamespace(grid=[[SimpleNamespace(text="a"), SimpleNamespace(text="b")]])
    found = blocks_of(
        Document(
            [
                item("section_header", "1  Introduction"),
                item("table", "", data=cells),
                item("picture", ""),
                SimpleNamespace(label=SimpleNamespace(value="text"), text="no position", prov=[]),
            ]
        ),
        set[str](),
    )
    assert [(b.kind, b.text) for b in found] == [("heading", "1 Introduction"), ("table", "a | b")]
    assert found[0].boxes == (Box(1, 0.1, 0.025, 0.7, 0.125),)


def stand_ins(monkeypatch: pytest.MonkeyPatch, status: str = "success") -> list[tuple[int, int]]:
    ranges: list[tuple[int, int]] = []

    class Converter:
        def __init__(self, **settings: object) -> None:
            pass

        def convert(self, source: object, page_range: tuple[int, int]) -> SimpleNamespace:
            ranges.append(page_range)
            items = [item("text", f"pages from {page_range[0]}")]
            return SimpleNamespace(status=SimpleNamespace(value=status), document=Document(items))

    def settings(**given: object) -> dict[str, object]:
        return given

    def version(_: str) -> str:
        return "9.9"

    modules: dict[str, SimpleNamespace] = {
        "docling.document_converter": SimpleNamespace(
            DocumentConverter=Converter, PdfFormatOption=settings
        ),
        "docling.datamodel.base_models": SimpleNamespace(
            InputFormat=SimpleNamespace(PDF="pdf"), DocumentStream=settings
        ),
        "docling.datamodel.pipeline_options": SimpleNamespace(PdfPipelineOptions=settings),
        "docling_core.types.doc": SimpleNamespace(
            ContentLayer=SimpleNamespace(BODY="body", FURNITURE="furniture")
        ),
    }
    monkeypatch.setattr("importlib.metadata.version", version)
    monkeypatch.setattr(importlib, "import_module", modules.__getitem__)  # last: setattr uses it
    return ranges


def test_a_long_paper_is_converted_in_steps_that_report_progress(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ranges = stand_ins(monkeypatch)
    steps: list[float] = []
    parsed = DoclingParser("/models").parse(b"pdf", 12, steps.append)
    assert ranges == [(1, 5), (6, 10), (11, 12)]
    assert steps == [5 / 12, 10 / 12, 1.0]
    assert [b.text for b in parsed.blocks] == ["pages from 1", "pages from 6", "pages from 11"]
    assert parsed.parser == "docling 9.9"


def test_a_partial_conversion_is_a_failure_not_a_shorter_paper(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stand_ins(monkeypatch, "partial_success")
    with pytest.raises(RuntimeError, match="partial_success"):
        DoclingParser().parse(b"pdf", 3, lambda _: None)


def test_available_asks_whether_docling_is_installed(monkeypatch: pytest.MonkeyPatch) -> None:
    def nothing(_: str) -> None:
        return None

    monkeypatch.setattr("importlib.util.find_spec", nothing)
    assert docling_parser.available() is False
