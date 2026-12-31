"""Reading each source's answer (D44). The samples follow the sources' documented shapes
(checked 2026-12-30); a real recording is added when the keys exist."""

from __future__ import annotations

import pytest

from litlens_core.papers import can_add, clean_host, is_arxiv_host
from litlens_core.papers.parse import (
    abstract_from_index,
    arxiv_id_from,
    parse_arxiv,
    parse_arxiv_licence,
    parse_openalex,
    parse_semantic_scholar,
)

WORK = {
    "id": "https://openalex.org/W2741809807",
    "doi": "https://doi.org/10.7717/peerj.4375",
    "title": "The state of OA",
    "publication_year": 2018,
    "authorships": [
        {"author": {"display_name": "Ann Author"}},
        {"author": {"display_name": "Bo B"}},
    ],
    "abstract_inverted_index": {"We": [0], "study": [1], "OA": [2, 4], "and": [3], "more.": [5]},
    "primary_location": {"source": {"display_name": "PeerJ"}, "license": "cc-by"},
    "best_oa_location": {"license": "cc-by", "landing_page_url": "https://peerj.com/x"},
    "locations": [{"landing_page_url": "https://arxiv.org/abs/1801.00001v2", "pdf_url": None}],
    "has_content": {"pdf": True, "grobid_xml": False},
}


def test_an_openalex_work_becomes_a_result_with_its_licence_from_the_best_open_location() -> None:
    (r,) = parse_openalex({"results": [WORK]})
    assert r.title == "The state of OA" and r.year == 2018 and r.venue == "PeerJ"
    assert r.authors == ("Ann Author", "Bo B") and r.doi == "10.7717/peerj.4375"
    assert r.abstract == "We study OA and OA more."
    assert r.arxiv_id == "1801.00001" and r.has_pdf
    assert r.source_link == "https://openalex.org/W2741809807"
    assert r.routes[0].source == "openalex" and r.routes[0].licence == "cc-by"
    assert can_add(r.routes[0].licence)


def test_missing_values_stay_empty_and_a_licence_on_another_location_is_not_borrowed() -> None:
    work = {"id": "https://openalex.org/W5", "primary_location": {"license": "cc-by"}}
    (r,) = parse_openalex({"results": [work]})
    assert (r.title, r.year, r.abstract, r.venue, r.doi, r.arxiv_id) == (None,) * 6
    assert r.authors == () and not r.has_pdf
    assert r.routes[0].licence is None  # only best_oa_location counts for the copy we would fetch


def test_a_work_without_a_good_id_is_skipped_and_links_are_built_not_copied() -> None:
    bad = {"id": "https://evil.example/W1", "title": "x"}
    ok = {**WORK, "id": "https://openalex.org/W9", "landing_page_url": "https://evil.example"}
    out = parse_openalex({"results": [bad, ok, "junk", None]})
    assert [r.source_link for r in out] == ["https://openalex.org/W9"]
    assert parse_openalex({}) == [] and parse_openalex({"results": "x"}) == []


def test_openalex_licence_names_are_normalised() -> None:
    nc = {**WORK, "best_oa_location": {"license": "cc-by-nc"}}
    (r,) = parse_openalex({"results": [nc]})
    assert r.routes[0].licence == "cc-by-nc" and not can_add(r.routes[0].licence)


def test_an_abstract_is_rebuilt_in_word_order() -> None:
    assert abstract_from_index({"b": [1], "a": [0]}) == "a b"
    assert abstract_from_index({}) is None and abstract_from_index(None) is None
    assert abstract_from_index({"x": [-1, 10**9]}) is None  # impossible places are ignored


@pytest.mark.parametrize(
    ("urls", "doi", "expected"),
    [
        (["https://arxiv.org/abs/2001.00001v3"], None, "2001.00001"),
        (["https://arxiv.org/pdf/2001.00001.pdf"], None, "2001.00001"),
        ([None, "https://example.org"], "10.48550/arXiv.2001.00001", "2001.00001"),
        (["https://arxiv.org/abs/hep-th/9901001"], None, "hep-th/9901001"),
        (["https://example.org"], "10.1/x", None),
    ],
)
def test_an_arxiv_id_is_found_in_an_address_or_an_arxiv_doi(
    urls: list[object], doi: str | None, expected: str | None
) -> None:
    assert arxiv_id_from(urls, doi) == expected


ATOM = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">
 <entry>
  <id>http://arxiv.org/abs/2001.00001v2</id>
  <published>2020-01-02T10:00:00Z</published>
  <title>A  Title
   Over Two Lines</title>
  <summary> A summary. </summary>
  <author><name>Ann Author</name></author><author><name>Bo B</name></author>
  <arxiv:doi>10.1/abc</arxiv:doi><arxiv:journal_ref>J. Things 3 (2020)</arxiv:journal_ref>
  <link href="http://arxiv.org/pdf/2001.00001v2" rel="related" type="application/pdf" title="pdf"/>
 </entry>
 <entry><id>http://evil.example/abs/2002.1</id><title>skip me</title></entry>
</feed>"""


def test_an_arxiv_entry_becomes_a_result_with_no_licence() -> None:
    (r,) = parse_arxiv(ATOM)
    assert r.title == "A Title Over Two Lines" and r.year == 2020 and r.abstract == "A summary."
    assert r.authors == ("Ann Author", "Bo B") and r.doi == "10.1/abc" and r.venue
    assert r.arxiv_id == "2001.00001" and r.source_link == "https://arxiv.org/abs/2001.00001"
    assert r.routes[0].source == "arxiv" and r.routes[0].licence is None and r.has_pdf


@pytest.mark.parametrize(
    "text",
    [
        "",
        "not xml",
        "<feed><entry>",
        '<!DOCTYPE feed [<!ENTITY a "aaaa">]><feed xmlns="http://www.w3.org/2005/Atom"/>',
        "<!doctype x><feed/>",
        "<feed>" + "x" * 2_000_001 + "</feed>",
    ],
)
def test_bad_dangerous_or_huge_xml_gives_nothing(text: str) -> None:
    assert parse_arxiv(text) == [] and parse_arxiv_licence(text) is None


def test_the_licence_in_arxivs_own_record_is_read_and_nothing_else_is_assumed() -> None:
    record = (
        '<OAI-PMH xmlns="http://www.openarchives.org/OAI/2.0/"><GetRecord><record><metadata>'
        '<arXiv xmlns="http://arxiv.org/OAI/arXiv/"><id>2001.00001</id>'
        "<license>http://creativecommons.org/licenses/by/4.0/</license></arXiv></metadata>"
        "</record></GetRecord></OAI-PMH>"
    )
    assert parse_arxiv_licence(record) == "cc-by"
    assert (
        parse_arxiv_licence(record.replace("licenses/by/4.0/", "licenses/by-nc/4.0/")) == "cc-by-nc"
    )
    assert (
        parse_arxiv_licence(
            record.replace("<license>", "<licence>").replace("</license>", "</licence>")
        )
        is None
    )


S2 = {
    "recommendedPapers": [
        {
            "paperId": "a" * 40,
            "title": "Related Work",
            "authors": [{"authorId": "1", "name": "Cy C"}],
            "year": 2021,
            "abstract": "Abs.",
            "venue": "ACL",
            "externalIds": {"DOI": "10.5/Z", "ArXiv": "2101.00002v1"},
            "openAccessPdf": {"url": "https://evil.example/x.pdf", "status": "GOLD"},
        },
        {"paperId": "not-an-id", "title": "skip"},
    ]
}


def test_semantic_scholar_results_never_offer_a_file_and_links_are_built_from_the_id() -> None:
    (r,) = parse_semantic_scholar(S2)
    assert r.title == "Related Work" and r.doi == "10.5/z" and r.arxiv_id == "2101.00002"
    assert r.source_link == "https://www.semanticscholar.org/paper/" + "a" * 40
    assert not r.has_pdf and r.routes[0].licence is None
    assert parse_semantic_scholar({}) == []


# ── where the best copy is hosted (the one-click rule, 2026-12-31) ──────────────────────────
def work_with(best: dict[str, object]) -> dict[str, object]:
    return {**WORK, "best_oa_location": {"license": "cc-by", **best}}


def host_of(best: dict[str, object]) -> str | None:
    (r,) = parse_openalex({"results": [work_with(best)]})
    return r.routes[0].copy_host


def test_the_host_of_the_best_copy_is_kept_pdf_address_first() -> None:
    assert host_of({"pdf_url": "https://aclanthology.org/2023.emnlp-main.495.pdf"}) == (
        "aclanthology.org"
    )
    both: dict[str, object] = {
        "pdf_url": "https://aclanthology.org/x.pdf",
        "landing_page_url": "https://doi.org/10.1/x",
    }
    assert host_of(both) == "aclanthology.org"
    other: dict[str, object] = {
        "pdf_url": "https://aclanthology.org/x.pdf",
        "landing_page_url": "https://publisher.example.org/a",
    }
    assert host_of(other) == "aclanthology.org"  # the file's own address, not the page about it
    assert host_of({"landing_page_url": "https://peerj.com/articles/4375/"}) == "peerj.com"
    assert host_of({"pdf_url": None, "landing_page_url": "https://Journal.Example.ORG/a"}) == (
        "journal.example.org"
    )


def test_a_doi_resolver_or_nothing_says_nothing_about_where_the_copy_is() -> None:
    assert host_of({"landing_page_url": "https://doi.org/10.7717/peerj.4375"}) is None
    assert host_of({"landing_page_url": "https://dx.doi.org/10.1/x"}) is None
    assert host_of({}) is None


@pytest.mark.parametrize(
    "url",
    [
        "http://aclanthology.org/x.pdf",  # not https
        "https://localhost/x.pdf",  # no dot
        "https://a..b.org/x",
        "https://-bad.org/x",
        "https://exa mple.org/x",
        "ftp://aclanthology.org/x",
        "not an address",
        "",
        None,
        42,
    ],
)
def test_only_a_plain_host_name_over_https_is_kept(url: object) -> None:
    assert clean_host(url) is None


def test_a_host_name_is_short_and_made_of_plain_characters() -> None:
    assert clean_host("https://" + "a" * 60 + ".org/x") == "a" * 60 + ".org"
    assert clean_host("https://" + "a" * 120 + ".org/x") is None
    assert clean_host("https://exämple.org/x") is None


def test_arxiv_is_arxiv_and_anything_under_it_and_nothing_that_merely_looks_like_it() -> None:
    assert is_arxiv_host("arxiv.org") and is_arxiv_host("export.arxiv.org")
    assert is_arxiv_host("ar5iv.labs.arxiv.org")
    assert not is_arxiv_host("notarxiv.org") and not is_arxiv_host("arxiv.org.evil.example")
    assert (
        not is_arxiv_host("aclanthology.org") and not is_arxiv_host(None) and not is_arxiv_host("")
    )
