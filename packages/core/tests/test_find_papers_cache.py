"""The signed cache of searches (D44): a row is believed only if the API signed it."""

from __future__ import annotations

from typing import Any

from litlens_core.papers import PaperResult, Route
from litlens_core.papers.cache import (
    MAX_QUERY_KEY,
    dump,
    load,
    query_key,
    sign,
    source_link,
    verify,
)

SECRET = "s3cret"


def sample() -> list[PaperResult]:
    return [
        PaperResult(
            title="A paper",
            authors=("Ada Lovelace",),
            year=2020,
            doi="10.1/x",
            arxiv_id="2001.00001",
            has_pdf=True,
            in_topic=True,
            routes=(Route("openalex", "W12", "cc-by"), Route("arxiv", "2001.00001", None)),
        )
    ]


def test_query_key_ignores_case_and_spacing_and_is_cut() -> None:
    assert query_key("  RAG   Evaluation\n") == "rag evaluation"
    assert len(query_key("a" * 500)) == MAX_QUERY_KEY


def test_the_open_filter_makes_a_different_key_that_still_fits() -> None:
    assert query_key("RAG  eval", only_open=True) == "rag eval |open"
    assert query_key("rag eval", only_open=True) != query_key("rag eval")
    assert len(query_key("a" * 500, only_open=True)) <= 300  # the table's limit


def test_source_link_is_built_from_a_valid_id_only() -> None:
    assert source_link("openalex", "W12") == "https://openalex.org/W12"
    assert source_link("arxiv", "2001.00001") == "https://arxiv.org/abs/2001.00001"
    assert source_link("openalex", "evil.example/x") is None
    assert source_link("nowhere", "W1") is None


def test_dump_never_keeps_the_students_in_topic_mark() -> None:
    assert "in_topic" not in dump(sample())[0]


def test_a_dumped_result_loads_back_with_its_routes_and_a_rebuilt_link() -> None:
    (back,) = load(dump(sample())) or []
    assert back.routes == sample()[0].routes
    assert back.source_link == "https://openalex.org/W12"
    assert back.in_topic is False
    assert back.doi == "10.1/x"


def test_load_refuses_anything_that_dump_would_not_write() -> None:
    good: dict[str, Any] = dump(sample())[0]

    def changed(**fields: Any) -> list[dict[str, Any]]:
        return [{**good, **fields}]

    assert load("nope") is None
    assert load([1]) is None
    assert load(changed(routes=[["openalex", "../../x", None]])) is None
    assert load(changed(routes=[])) is None
    assert load(changed(routes=[["openalex", "W1"]])) is None
    assert load(changed(authors=[1])) is None
    assert load(changed(year=True)) is None
    assert load(changed(routes=[["openalex", "W1", 5]])) is None


def test_a_signature_checks_only_for_the_same_source_query_data_and_secret() -> None:
    data = dump(sample())
    signature = sign(SECRET, "openalex", "rag", data)
    assert len(signature) == 64
    assert verify(SECRET, "openalex", "rag", data, signature)
    assert not verify(SECRET, "arxiv", "rag", data, signature)
    assert not verify(SECRET, "openalex", "other", data, signature)
    assert not verify("different", "openalex", "rag", data, signature)
    changed = [{**data[0], "title": "Changed"}]
    assert not verify(SECRET, "openalex", "rag", changed, signature)


def test_the_host_of_a_route_survives_the_cache_and_an_older_row_loads_without_one() -> None:
    result = PaperResult(
        title="t",
        routes=(Route("openalex", "W1", "cc-by", "aclanthology.org"),),
        source_link="https://openalex.org/W1",
    )
    (back,) = load(dump([result])) or []
    assert back.routes[0].copy_host == "aclanthology.org"
    old = dump([result])
    old[0]["routes"] = [["openalex", "W1", "cc-by"]]  # written before the host was kept
    (older,) = load(old) or []
    assert older.routes[0].copy_host is None


def test_a_stored_host_that_is_not_a_plain_host_name_rejects_the_whole_row() -> None:
    result = PaperResult(title="t", routes=(Route("openalex", "W1", "cc-by", "ok.org"),))
    for bad in ("not a host", "evil.org/x", "A.ORG", 5, ""):
        data = dump([result])
        data[0]["routes"] = [["openalex", "W1", "cc-by", bad]]
        assert load(data) is None, bad
