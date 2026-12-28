"""The pipeline's stages, refusals and disappearances, against a pretend Supabase."""

from collections.abc import Mapping
from typing import Any

import pytest

import pdfs
from fakes import PAPER, PATH, FakeEmbedder, FakeParser, FakeStore, pipeline
from litlens_core.document import Author, Block, Box, Metadata, ParsedDocument
from litlens_worker.arxiv import ArxivRecord
from litlens_worker.errors import PaperGoneError
from litlens_worker.pipeline import chunk_row, metadata_values


def test_a_paper_goes_through_the_stages_to_ready() -> None:
    store = FakeStore()
    outcome = pipeline(store).process(PAPER)
    assert outcome.result == "ready"
    statuses = [w["status"] for w in store.writes if "status" in w]
    assert statuses == ["parsing", "chunking", "embedding", "ready"]
    progress = [w["progress"] for w in store.writes if "progress" in w]
    assert progress == sorted(progress) and progress[0] == 5 and progress[-1] == 100
    assert store.row is not None and store.row["page_count"] == 3 and store.row["error"] is None
    assert [(c["ordinal"], c["chunker_version"], c["embedding_model"]) for c in store.chunks] == [
        (0, "v0", "test-model"),
        (1, "v0", "test-model"),
    ]
    assert store.chunks[0]["embedding"] == "[0.5,0.25]"
    assert store.chunks[1]["bboxes"] == [{"page": 2, "x0": 0, "y0": 0, "x1": 1, "y1": 1}]
    assert outcome.stats["chunks"] == 2 and outcome.stats["tokens_max"] <= 510


def test_running_it_again_replaces_rather_than_adds() -> None:
    store = FakeStore()
    pipeline(store).process(PAPER)
    first = store.chunks
    assert pipeline(store).process(PAPER).result == "ready"
    assert len(store.chunks) == len(first) == 2


def test_a_job_for_a_deleted_paper_touches_nothing() -> None:
    store = FakeStore()
    store.delete()
    assert pipeline(store).process(PAPER).result == "gone"
    assert store.log == ["paper"] and store.writes == []


def test_a_paper_still_uploading_is_left_alone() -> None:
    store = FakeStore()
    assert store.row is not None
    store.row["status"] = "uploading"
    assert pipeline(store).process(PAPER).result == "skipped"
    assert store.log == ["paper"]


@pytest.mark.parametrize("stage", ["parsing", "chunking", "embedding"])
def test_a_paper_deleted_mid_run_stops_there(stage: str) -> None:
    store = FakeStore()
    parser, embedder = FakeParser(), FakeEmbedder()

    def delete_at(values: Mapping[str, Any]) -> None:
        if values.get("status") == stage:
            store.delete()

    store.before_write = delete_at
    outcome = pipeline(store, parser, embedder=embedder).process(PAPER)
    assert outcome.result == "gone"
    assert store.chunks == [] and "replace" not in store.log
    assert embedder.texts == []
    assert parser.calls == (0 if stage == "parsing" else 1)


def test_deletion_noticed_by_parse_progress_stops_the_parser_without_the_fallback() -> None:
    store = FakeStore()
    fallback = FakeParser("second")

    def delete_during_parse(values: Mapping[str, Any]) -> None:
        if list(values) == ["progress"]:
            store.delete()

    store.before_write = delete_during_parse
    assert pipeline(store, fallback=fallback).process(PAPER).result == "gone"
    assert fallback.calls == 0


def test_deletion_noticed_between_embedding_batches() -> None:
    store = FakeStore()
    embedder = FakeEmbedder()

    def delete_during_embed(values: Mapping[str, Any]) -> None:
        if list(values) == ["progress"] and values["progress"] > 65:
            store.delete()

    store.before_write = delete_during_embed
    assert pipeline(store, embedder=embedder).process(PAPER).result == "gone"
    assert len(embedder.texts) == 1  # the second batch was never sent


def test_deletion_just_before_saving_leaves_no_chunks() -> None:
    store = FakeStore()

    class DeletesWhenDone(FakeEmbedder):
        def embed(self, texts: Any, on_progress: Any) -> Any:
            found = super().embed(texts, on_progress)
            store.delete()
            return found

    assert pipeline(store, embedder=DeletesWhenDone()).process(PAPER).result == "gone"
    assert store.chunks == [] and store.log[-1] == "replace"


@pytest.mark.parametrize(
    ("data", "reason"),
    [
        (pdfs.scanned(), "no_text_layer"),
        (pdfs.too_long(), "too_many_pages"),
        (pdfs.encrypted(), "encrypted_pdf"),
        (b"not a pdf", "corrupt_pdf"),
    ],
    ids=["scanned", "long", "encrypted", "corrupt"],
)
def test_refusals_say_why_and_parse_nothing(data: bytes, reason: str) -> None:
    store, parser = FakeStore(data=data), FakeParser()
    outcome = pipeline(store, parser).process(PAPER)
    assert (outcome.result, outcome.reason) == ("failed", reason)
    assert store.row is not None and (store.row["status"], store.row["error"]) == ("failed", reason)
    assert parser.calls == 0 and store.chunks == []
    assert store.data is not None  # kept: the student can see and delete it


def test_a_deletion_that_first_looks_like_a_missing_file_is_a_deletion() -> None:
    class DeletedBeforeDownload(FakeStore):
        def download(self, path: str) -> bytes | None:
            self.delete()
            return None

    store = DeletedBeforeDownload()
    outcome = pipeline(store).process(PAPER)
    assert (outcome.result, outcome.reason) == ("gone", None)


def test_a_missing_file_is_said() -> None:
    store = FakeStore(data=None)
    assert pipeline(store).process(PAPER).reason == "file_missing"


@pytest.mark.parametrize(("extra", "allowed"), [(0, True), (1, False)])
def test_the_real_size_is_checked_again_before_parsing(extra: int, allowed: bool) -> None:
    store, parser = FakeStore(), FakeParser()
    assert store.row is not None and store.data is not None
    store.row["file_size_bytes"] = len(store.data) - extra
    outcome = pipeline(store, parser).process(PAPER)
    if allowed:
        assert outcome.result == "ready"
    else:
        assert outcome.reason == "file_larger_than_declared"
        assert parser.calls == 0 and f"remove {PATH}" in store.log


def test_a_paper_with_nothing_to_chunk_is_refused() -> None:
    store = FakeStore()
    assert pipeline(store, FakeParser(blocks=())).process(PAPER).reason == "no_text"


def test_if_the_first_parser_fails_the_fallback_gets_a_turn() -> None:
    first, second = FakeParser(error=RuntimeError("boom")), FakeParser("second")
    store = FakeStore()
    outcome = pipeline(store, first, second).process(PAPER)
    assert (outcome.result, outcome.stats["parser"]) == ("ready", "second")
    progress = [w["progress"] for w in store.writes if "progress" in w]
    assert progress == sorted(progress)  # never goes backwards


def test_the_last_attempt_skips_the_first_parser() -> None:
    first, second = FakeParser(), FakeParser("second")
    pipeline(FakeStore(), first, second).process(PAPER, last_attempt=True)
    assert (first.calls, second.calls) == (0, 1)


def test_without_a_fallback_the_fault_comes_out_for_a_retry() -> None:
    with pytest.raises(RuntimeError):
        pipeline(FakeStore(), FakeParser(error=RuntimeError("boom"))).process(PAPER)


def test_an_embedding_fault_leaves_the_paper_for_a_retry() -> None:
    store = FakeStore()
    with pytest.raises(OSError):
        pipeline(store, embedder=FakeEmbedder(error=OSError())).process(PAPER)
    assert store.chunks == [] and store.row is not None and store.row["status"] == "embedding"


def test_paper_gone_is_not_an_error_anyone_else_sees() -> None:
    assert not isinstance(PaperGoneError(), ValueError)


def test_only_found_metadata_is_written_and_a_title_is_never_replaced() -> None:
    def document(metadata: Metadata) -> ParsedDocument:
        return ParsedDocument((), 1, metadata, "x")

    assert metadata_values(document(Metadata()), None) == {}
    full = Metadata("T", (Author("Doe", "Jane"),), 2024, "J", "10.1/x")
    assert metadata_values(document(full), None) == {
        "title": "T",
        "authors": [{"family": "Doe", "given": "Jane"}],
        "year": 2024,
        "journal": "J",
        "doi": "10.1/x",
        "metadata_sources": {k: "pdf" for k in ("title", "authors", "year", "journal", "doi")},
    }
    assert "title" not in metadata_values(document(full), "Mine")


def test_a_chunk_row_matches_the_database_function() -> None:
    store = FakeStore()
    pipeline(store).process(PAPER)
    columns = set(store.chunks[0])
    sql = (
        __import__("pathlib").Path(__file__).parents[2]
        / "supabase/migrations/20261228090000_chunk_header.sql"
    ).read_text()
    declared = sql.split("jsonb_to_recordset(new_chunks) as n (")[1].split(");")[0]
    assert columns == {part.split()[0] for part in declared.split(",")}
    assert chunk_row.__name__ == "chunk_row"


class FoundOnArxiv:
    def lookup(self, arxiv_id: str) -> ArxivRecord | None:
        return ArxivRecord("The Arxiv Title", (), 2023)


def test_every_chunk_is_stored_with_a_header_and_embedded_with_a_short_one() -> None:
    store, embedder = FakeStore(), FakeEmbedder()
    assert store.row is not None
    store.row["title"] = "My Paper"
    pipeline(store, embedder=embedder).process(PAPER)
    assert [c["header"] for c in store.chunks] == [
        "My Paper \u2014 Abstract",
        "My Paper \u2014 Introduction",
    ]
    # The passage is stored exactly as the paper says it; the header is only in the embedded text.
    assert [c["text"] for c in store.chunks] == ["Something was studied.", "It was measured."]
    assert embedder.texts == [
        "My Paper \u2014 Abstract\nSomething was studied.",
        "My Paper \u2014 Introduction\nIt was measured.",
    ]


def test_the_header_uses_the_title_the_paper_ends_up_with() -> None:
    """arXiv's title is looked up before embedding, so a paper with no title still gets one."""
    store, embedder = FakeStore(), FakeEmbedder()
    parser = FakeParser(
        blocks=(Block("body", "See arXiv:2303.08896v2 for more.", (Box(1, 0, 0, 1, 1),), "Intro"),)
    )
    run = pipeline(store, parser, embedder=embedder)
    run.arxiv = FoundOnArxiv()
    run.process(PAPER)
    assert [c["header"] for c in store.chunks] == ["The Arxiv Title \u2014 Intro"]
    assert embedder.texts[0].startswith("The Arxiv Title \u2014 Intro\n")


def test_a_paper_with_no_title_anywhere_has_only_the_section_in_its_header() -> None:
    store = FakeStore()
    pipeline(store).process(PAPER)
    assert [c["header"] for c in store.chunks] == ["Abstract", "Introduction"]
