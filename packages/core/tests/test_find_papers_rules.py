"""Finding papers (D44): licences, hosts, merging and the result ids. Pure rules."""

from __future__ import annotations

import pytest

from litlens_core.papers import (
    PDF_HOSTS,
    PaperResult,
    Route,
    arxiv_licence,
    can_add,
    check_hop,
    check_pdf_url,
    dedupe,
    is_public_address,
    looks_like_pdf,
    mark_in_topic,
    normalise_licence,
    parse_result_id,
    result_id,
    title_key,
)


# ── licences ────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("raw", ["cc-by", "CC-BY", "cc-by-sa", "cc0", "CC0", "cc_by", " cc-by "])
def test_these_licences_allow_a_copy(raw: str) -> None:
    assert can_add(normalise_licence(raw))


@pytest.mark.parametrize(
    "raw",
    [
        None,
        "",
        "  ",
        "cc-by-nc",
        "cc-by-nd",
        "cc-by-nc-sa",
        "cc-by-nc-nd",
        "other-oa",
        "publisher-specific-oa",
        "public-domain",
        "mit",
        "arxiv-nonexclusive",
        "all rights reserved",
    ],
)
def test_every_other_licence_and_a_missing_one_does_not(raw: str | None) -> None:
    assert not can_add(normalise_licence(raw))


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("http://creativecommons.org/licenses/by/4.0/", "cc-by"),
        ("https://creativecommons.org/licenses/by/3.0", "cc-by"),
        ("http://creativecommons.org/licenses/by-sa/4.0/", "cc-by-sa"),
        ("http://creativecommons.org/licenses/by-nc/4.0/", "cc-by-nc"),
        ("http://creativecommons.org/licenses/by-nc-sa/4.0/", "cc-by-nc-sa"),
        ("http://creativecommons.org/licenses/by-nd/4.0/", "cc-by-nd"),
        ("http://creativecommons.org/publicdomain/zero/1.0/", "cc0"),
        ("https://creativecommons.org/share-your-work/public-domain/cc0/", "cc0"),
        ("http://arxiv.org/licenses/nonexclusive-distrib/1.0/", "arxiv-nonexclusive"),
        (None, None),
        ("", None),
    ],
)
def test_arxivs_own_licence_urls_are_read(url: str | None, expected: str | None) -> None:
    assert arxiv_licence(url) == expected


def test_only_the_three_licences_pass_after_reading_arxivs_urls() -> None:
    assert can_add(arxiv_licence("http://creativecommons.org/licenses/by/4.0/"))
    assert not can_add(arxiv_licence("http://creativecommons.org/licenses/by-nc/4.0/"))
    assert not can_add(arxiv_licence("http://arxiv.org/licenses/nonexclusive-distrib/1.0/"))
    # A look-alike address is not a Creative Commons licence.
    assert not can_add(arxiv_licence("http://evil.example/creativecommons.org/licenses/by/4.0/"))


# ── where a PDF may come from ───────────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    "url",
    [
        "https://arxiv.org/pdf/2401.01234",
        "https://export.arxiv.org/pdf/2401.01234v2",
        "https://content.openalex.org/works/W123.pdf",
    ],
)
def test_the_listed_hosts_over_https_are_fine(url: str) -> None:
    assert check_pdf_url(url) is None


@pytest.mark.parametrize(
    "url",
    [
        "http://arxiv.org/pdf/2401.01234",  # not https
        "https://evil.example/a.pdf",
        "https://arxiv.org.evil.example/a.pdf",
        "https://evilarxiv.org/a.pdf",
        "https://arxiv.org@evil.example/a.pdf",
        "https://user:pw@arxiv.org/a.pdf",
        "https://arxiv.org:8443/a.pdf",
        "https://127.0.0.1/a.pdf",
        "https://[::1]/a.pdf",
        "https://169.254.169.254/latest/meta-data",
        "file:///etc/passwd",
        "ftp://arxiv.org/a.pdf",
        "//arxiv.org/a.pdf",
        "not a url",
        "",
    ],
)
def test_anything_else_is_refused(url: str) -> None:
    assert check_pdf_url(url) is not None


def test_a_redirect_is_checked_like_a_first_address() -> None:
    here = "https://arxiv.org/pdf/2401.01234"
    assert check_hop(here, "/pdf/2401.01234v2") is None
    assert check_hop(here, "https://export.arxiv.org/pdf/2401.01234") is None
    assert check_hop(here, "https://evil.example/x.pdf") is not None
    assert check_hop(here, "http://arxiv.org/pdf/2401.01234") is not None
    assert check_hop(here, "https://10.0.0.1/x") is not None


@pytest.mark.parametrize(
    ("address", "ok"),
    [
        ("151.101.1.1", True),
        ("2606:4700::1111", True),
        ("127.0.0.1", False),
        ("10.1.2.3", False),
        ("192.168.0.1", False),
        ("172.16.5.5", False),
        ("169.254.169.254", False),
        ("0.0.0.0", False),
        ("::1", False),
        ("fe80::1", False),
        ("fc00::1", False),
        ("::ffff:127.0.0.1", False),
        ("224.0.0.1", False),
        ("not an address", False),
    ],
)
def test_only_public_addresses_are_allowed(address: str, ok: bool) -> None:
    assert is_public_address(address) is ok


def test_a_pdf_starts_with_its_marker_and_nothing_else_does() -> None:
    assert looks_like_pdf(b"%PDF-1.7\n%...")
    assert looks_like_pdf(b"\n\n%PDF-1.4")
    assert not looks_like_pdf(b"<html><body>Not found</body></html>")
    assert not looks_like_pdf(b"")
    assert not looks_like_pdf(b"x" * 2000 + b"%PDF-")  # too late to be the start of a file


def test_the_host_list_is_exactly_arxiv_and_openalex_content() -> None:
    assert {"arxiv.org", "export.arxiv.org", "content.openalex.org"} == PDF_HOSTS


# ── result ids ──────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    "value",
    [
        "openalex:W2741809807",
        "arxiv:2401.01234",
        "arxiv:hep-th/9901001",
    ],
)
def test_a_good_result_id_round_trips(value: str) -> None:
    source, sid = parse_result_id(value) or ("", "")
    assert result_id(source, sid) == value


@pytest.mark.parametrize(
    "value",
    [
        "",
        "openalex",
        "openalex:",
        "openalex:w123",
        "openalex:W123/../x",
        "openalex:https://evil.example",
        "arxiv:2401.012",
        "arxiv:2401.01234; drop",
        "evil:W1",
        "semanticscholar:abc",
        "semanticscholar:" + "a" * 40,  # no longer a source (OpenAlex finds similar papers)
        "openalex:W" + "1" * 13,
        "openalex:W1\n",
        "OPENALEX:W1",
    ],
)
def test_anything_else_is_not_a_result_id(value: str) -> None:
    assert parse_result_id(value) is None


# ── merging ─────────────────────────────────────────────────────────────────────────────────
def hit(source: str, sid: str, **kw: object) -> PaperResult:
    return PaperResult(routes=(Route(source, sid),), **kw)  # type: ignore[arg-type]


def test_the_same_doi_is_one_paper_and_keeps_both_routes() -> None:
    a = hit("openalex", "W1", title="A Title", doi="10.1/X", year=2020)
    b = hit("arxiv", "2001.00001", title="A title!", doi="https://doi.org/10.1/x", abstract="abs")
    (one,) = dedupe([a, b])
    assert [r.source for r in one.routes] == ["openalex", "arxiv"]
    assert one.abstract == "abs" and one.title == "A Title"  # gaps filled, first value kept


def test_the_same_arxiv_id_without_its_version_is_one_paper() -> None:
    a = hit("openalex", "W1", arxiv_id="2001.00001v2")
    b = hit("arxiv", "2001.00001", arxiv_id="2001.00001")
    assert len(dedupe([a, b])) == 1


def test_the_same_title_and_year_is_one_paper_but_not_the_same_title_in_another_year() -> None:
    a = hit("openalex", "W1", title="Attention: Is All You Need", year=2017)
    b = hit("arxiv", "1706.03762", title="attention is all you need", year=2017)
    c = hit("arxiv", "1706.03763", title="Attention Is All You Need", year=2018)
    assert len(dedupe([a, b])) == 1
    assert len(dedupe([a, c])) == 2


def test_results_with_nothing_to_match_on_are_kept_apart() -> None:
    assert len(dedupe([hit("openalex", "W1"), hit("openalex", "W2")])) == 2


def test_a_chain_of_matches_joins_into_one() -> None:
    a = hit("openalex", "W1", doi="10.1/x")
    b = hit("arxiv", "2001.00001", doi="10.1/x", arxiv_id="2001.00001")
    c = hit("openalex", "W2", arxiv_id="2001.00001v3")
    (one,) = dedupe([a, b, c])
    assert len(one.routes) == 3


def test_merging_keeps_the_order_of_first_appearance() -> None:
    items = [hit("openalex", f"W{i}", doi=f"10.1/{i}") for i in range(4)]
    assert [r.doi for r in dedupe([*items, hit("arxiv", "2001.00001", doi="10.1/1")])] == [
        "10.1/0",
        "10.1/1",
        "10.1/2",
        "10.1/3",
    ]


def test_title_key_ignores_case_accents_and_punctuation() -> None:
    assert title_key("Résumé: A Study!", 2020) == title_key("resume a study", 2020)
    assert title_key(None, 2020) is None and title_key("!!!", 2020) is None


def test_papers_already_in_the_topic_are_marked_by_doi_arxiv_id_or_title_and_year() -> None:
    results = [
        hit("openalex", "W1", doi="10.1/a"),
        hit("arxiv", "2001.00001", arxiv_id="2001.00001"),
        hit("openalex", "W3", title="Same Title", year=2021),
        hit("openalex", "W4", title="Other", year=2021),
    ]
    held = [
        {"doi": "https://doi.org/10.1/A"},
        {"arxiv_id": "2001.00001v1"},
        {"title": "same title", "year": 2021},
    ]
    assert [r.in_topic for r in mark_in_topic(results, held)] == [True, True, True, False]
    assert not any(r.in_topic for r in mark_in_topic(results, []))
