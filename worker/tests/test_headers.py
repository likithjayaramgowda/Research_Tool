"""Headers for papers already processed: what is written, what is never touched, what is listed."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

import pytest

from litlens_worker.headers import GROUP, TO_VERSION, upgrade_all, upgrade_one
from litlens_worker.store import Row

PAPER = "p1"


def chunk(i: int, section: str | None, text: str = "A passage.", flagged: bool = False) -> Row:
    return {
        "id": f"c{i}",
        "ordinal": i,
        "section": section,
        "text": text,
        "is_reference": flagged,
        "embedding_model": "m",
        "chunker_version": "v0",
    }


@dataclass
class Store:
    chunks: list[Row]
    status: str = "ready"
    title: str | None = "Ragas"
    cited: set[str] = field(default_factory=set[str])
    gone_after: int | None = None
    writes: list[tuple[str, Mapping[str, object]]] = field(
        default_factory=list[tuple[str, Mapping[str, object]]]
    )

    def paper(self, paper_id: str) -> Row | None:
        return {"id": paper_id, "status": self.status, "title": self.title}

    def chunks_at(self, paper_id: str, version: str) -> list[Row]:
        return [c for c in self.chunks if c["chunker_version"] == version]

    def cited_chunk_ids(self) -> set[str]:
        return self.cited

    def update_chunk(self, chunk_id: str, values: Mapping[str, object]) -> bool:
        if self.gone_after is not None and len(self.writes) >= self.gone_after:
            return False
        self.writes.append((chunk_id, values))
        for c in self.chunks:
            if c["id"] == chunk_id:
                c.update(values)
        return True

    def papers_with_chunker(self, version: str, collection_id: str | None = None) -> list[str]:
        return [PAPER] if self.chunks_at(PAPER, version) else []


@dataclass
class Embedder:
    model: str = "m"
    texts: list[str] = field(default_factory=list[str])

    def embed(
        self, texts: Sequence[str], on_progress: Callable[[float], None]
    ) -> tuple[str, list[list[float]]]:
        self.texts += texts
        return self.model, [[0.5, 0.25] for _ in texts]


def words(text: str) -> int:
    return len(text.split())


def run(store: Store, embedder: Embedder | None = None, write: bool = True) -> dict[str, object]:
    done = upgrade_one(store, embedder or Embedder(), words, PAPER, store.cited, write=write)
    return dict(done)


def test_a_dry_run_counts_and_writes_nothing() -> None:
    store = Store([chunk(0, "Results"), chunk(1, "Acknowledgements")])
    embedder = Embedder()
    done = run(store, embedder, write=False)
    assert done == {
        "result": "would_upgrade",
        "passages": 2,
        "flagged": 1,
        "cited_end_matter": [],
    }
    assert store.writes == [] and embedder.texts == []


def test_every_passage_gets_a_header_a_new_vector_and_the_new_version() -> None:
    store = Store([chunk(0, "3.1 Results"), chunk(1, None)])
    embedder = Embedder()
    assert run(store, embedder)["result"] == "upgraded"
    assert [(i, v["header"], v["chunker_version"]) for i, v in store.writes] == [
        ("c0", "Ragas — Results", TO_VERSION),
        ("c1", "Ragas", TO_VERSION),
    ]
    assert all(v["embedding"] == "[0.5,0.25]" for _, v in store.writes)
    assert embedder.texts == ["Ragas — Results\nA passage.", "Ragas\nA passage."]


def test_text_and_id_are_never_in_what_is_written() -> None:
    store = Store([chunk(0, "Results")])
    run(store)
    (_, values), *rest = store.writes
    assert not rest
    assert set(values) == {"header", "embedding", "chunker_version"}


def test_end_matter_is_flagged_and_other_sections_are_not() -> None:
    store = Store([chunk(0, "Results"), chunk(1, "Data Availability"), chunk(2, "Funding")])
    run(store)
    assert {i: v.get("is_reference") for i, v in store.writes} == {
        "c0": None,
        "c1": True,
        "c2": True,
    }


def test_a_passage_a_published_answer_cites_is_listed_and_not_flagged() -> None:
    store = Store([chunk(0, "Acknowledgements"), chunk(1, "Funding")], cited={"c0"})
    done = run(store)
    assert done["cited_end_matter"] == ["c0"] and done["flagged"] == 1
    flagged = {i for i, v in store.writes if v.get("is_reference")}
    assert flagged == {"c1"}
    # It still gets its header and vector like every other passage.
    assert {i for i, _ in store.writes} == {"c0", "c1"}


def test_a_dry_run_lists_cited_end_matter_too() -> None:
    store = Store([chunk(0, "Funding")], cited={"c0"})
    assert run(store, write=False)["cited_end_matter"] == ["c0"]


def test_a_passage_already_flagged_is_not_counted_again() -> None:
    store = Store([chunk(0, "Funding", flagged=True)])
    assert run(store, write=False)["flagged"] == 0


def test_a_second_run_finds_nothing_to_do() -> None:
    store = Store([chunk(0, "Funding")])
    run(store)
    assert run(store)["result"] == "nothing_to_do"
    assert len(store.writes) == 1


def test_a_stopped_run_carries_on_with_what_is_left() -> None:
    store = Store([chunk(i, "Results") for i in range(GROUP + 5)])
    store.chunks[0].update(chunker_version=TO_VERSION)  # done by an earlier run
    assert run(store)["passages"] == GROUP + 4
    assert len(store.writes) == GROUP + 4


def test_a_paper_still_processing_is_left_alone() -> None:
    store = Store([chunk(0, "Funding")], status="parsing")
    assert run(store)["result"] == "skipped" and store.writes == []


def test_a_paper_deleted_midway_is_reported_gone() -> None:
    store = Store([chunk(0, "Results"), chunk(1, "Results")], gone_after=1)
    assert run(store)["result"] == "gone"


def test_vectors_from_another_model_are_refused() -> None:
    store = Store([chunk(0, "Results")])
    with pytest.raises(RuntimeError):
        run(store, Embedder(model="other"))
    assert store.writes == []


def test_a_paper_with_no_title_gets_the_section_alone() -> None:
    store = Store([chunk(0, "Results")], title=None)
    run(store)
    assert store.writes[0][1]["header"] == "Results"


def test_upgrade_all_goes_through_the_papers_and_survives_one_failing() -> None:
    store = Store([chunk(0, "Funding")])
    done = upgrade_all(store, Embedder(), words, write=True)
    assert done[PAPER]["result"] == "upgraded"
    broken = Store([chunk(0, "Funding")])
    failed = upgrade_all(broken, Embedder(model="other"), words, write=True)
    assert failed[PAPER]["result"] == "error"
