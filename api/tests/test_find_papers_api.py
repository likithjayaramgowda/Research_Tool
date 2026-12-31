"""Find papers (D44): search, fallback, cache, the licence rule and the download safety rules.

The sources are answered from recorded-shape samples (no network, no keys): a `Net` stands in for
`http_fetch` and keeps every request, so a test can say what was and was not asked.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import pytest
from fake_supabase import ANON_KEY, COLLECTION, URL, USER, FakeSupabase
from fastapi.testclient import TestClient

from app import find_papers
from app.errors import ERRORS, all_codes
from app.fetch import Fetched, FetchError, TooLargeError
from app.main import app
from app.supabase import Reply

client = TestClient(app)
AUTH = {"Authorization": "Bearer header.payload.signature"}
SECRET = "cache-secret"
PDF = b"%PDF-1.7\n" + b"x" * 100
UPLOADING: dict[str, Any] = {
    "id": "p",
    "status": "uploading",
    "storage_path": "x",
    "file_size_bytes": 1,
}

WORK = {
    "id": "https://openalex.org/W2741809807",
    "doi": "https://doi.org/10.7717/peerj.4375",
    "title": "The state of OA",
    "publication_year": 2018,
    "authorships": [{"author": {"display_name": "Ann Author"}}],
    "abstract_inverted_index": {"We": [0], "study": [1]},
    "primary_location": {"source": {"display_name": "PeerJ"}, "license": "cc-by"},
    "best_oa_location": {"license": "cc-by"},
    "locations": [],
    "has_content": {"pdf": True},
}
NC_WORK = {
    **WORK,
    "id": "https://openalex.org/W7",
    "doi": None,
    "title": "Closed one",
    "best_oa_location": {"license": "cc-by-nc"},
}
ARXIV_WORK = {
    **WORK,
    "id": "https://openalex.org/W8",
    "doi": None,
    "title": "On arXiv",
    "locations": [{"landing_page_url": "https://arxiv.org/abs/2001.00001v2"}],
}


def best_at(
    work_id: str, title: str, pdf: str, licence: str = "cc-by", arxiv: str | None = None
) -> dict[str, Any]:
    """A work whose best open copy is at `pdf`, optionally with a preprint on arXiv as well."""
    locations = [{"landing_page_url": f"https://arxiv.org/abs/{arxiv}"}] if arxiv else []
    return {
        **WORK,
        "id": f"https://openalex.org/{work_id}",
        "doi": None,
        "title": title,
        "best_oa_location": {"license": licence, "pdf_url": pdf, "landing_page_url": pdf},
        "locations": locations,
    }


#: The two ACL Anthology papers that have an arXiv preprint too (found 2026-12-30). arXiv's own
#: record calls both non-exclusive, but the file OpenAlex holds is the ACL copy, which is CC BY.
ACL_ONE = best_at(
    "W4389519118",
    "Active RAG",
    "https://aclanthology.org/2023.emnlp-main.495.pdf",
    arxiv="2305.06983",
)
ACL_TWO = best_at(
    "W4410705984",
    "Corrective RAG",
    "https://aclanthology.org/2026.findings-aacl.151.pdf",
    arxiv="2401.15884",
)
#: A paper whose best open copy is the arXiv one.
ARXIV_ONLY = best_at(
    "W4415152171", "Only on arXiv", "https://arxiv.org/pdf/2504.08748", arxiv="2504.08748"
)
ATOM = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
 <entry><id>http://arxiv.org/abs/2002.00002v1</id><title>An arXiv paper</title>
 <summary>About things.</summary><published>2020-02-01T00:00:00Z</published>
 <author><name>Cy Author</name></author></entry>
</feed>"""


def oai(licence: str) -> bytes:
    return (
        '<OAI-PMH xmlns="http://www.openarchives.org/OAI/2.0/"><GetRecord><record><metadata>'
        f'<arXiv xmlns="http://arxiv.org/OAI/arXiv/"><id>2001.00001</id><license>{licence}'
        "</license></arXiv></metadata></record></GetRecord></OAI-PMH>"
    ).encode()


@dataclass
class Net:
    """Answers by host and path; remembers every request made (urls only, in order)."""

    openalex: Fetched | FetchError = field(
        default_factory=lambda: Fetched(200, json.dumps({"results": [WORK, NC_WORK]}).encode())
    )
    arxiv: Fetched | FetchError = field(default_factory=lambda: Fetched(200, ATOM.encode()))
    oai: Fetched | FetchError = field(
        default_factory=lambda: Fetched(200, oai("http://creativecommons.org/licenses/by/4.0/"))
    )
    work: Fetched | FetchError | None = None
    pdf: list[Fetched | FetchError] = field(default_factory=lambda: [Fetched(200, PDF)])
    requests: list[str] = field(default_factory=list[str])

    def __call__(
        self, method: str, url: str, headers: Mapping[str, str], timeout: float, limit: int
    ) -> Fetched:
        self.requests.append(url)
        if url.startswith("https://api.openalex.org/works/"):
            answer = self.work or Fetched(200, json.dumps(WORK).encode())
        elif url.startswith("https://api.openalex.org/"):
            answer = self.openalex
        elif url.startswith("https://export.arxiv.org/"):
            answer = self.arxiv
        elif url.startswith("https://oaipmh.arxiv.org/"):
            answer = self.oai
        else:
            answer = self.pdf.pop(0)
        if isinstance(answer, FetchError):
            raise answer
        return answer

    def asked(self, host: str) -> list[str]:
        return [u for u in self.requests if u.startswith(f"https://{host}")]


def no_sleep(_seconds: float) -> None:
    return None


@pytest.fixture
def net(monkeypatch: pytest.MonkeyPatch) -> Net:
    fake = Net()
    monkeypatch.setattr(find_papers, "http_fetch", fake)
    monkeypatch.setenv(find_papers.CACHE_SECRET_ENV, SECRET)
    monkeypatch.setenv(find_papers.OPENALEX_KEY_ENV, "oa-key")
    monkeypatch.setattr(find_papers.time, "sleep", no_sleep)
    return fake


def _code(response: Any) -> str:
    return str(response.json()["detail"]["code"])


def search(q: str = "open access", **extra: str) -> Any:
    return client.get("/api/v1/papers/search", params={"q": q, **extra}, headers=AUTH)


# ── search ──────────────────────────────────────────────────────────────────────────────────
def test_a_search_returns_results_marked_for_adding_by_licence(
    supabase: FakeSupabase, net: Net
) -> None:
    response = search()
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["answered_by"], body["fell_back"], body["cached"]) == ("openalex", False, False)
    by_title = {r["title"]: r for r in body["results"]}
    assert by_title["The state of OA"]["can_add"] is True
    assert by_title["The state of OA"]["id"] == "openalex:W2741809807"
    assert by_title["The state of OA"]["licence"] == "cc-by"
    assert by_title["Closed one"]["can_add"] is False  # NC: only "Open at source"
    assert by_title["Closed one"]["licence"] is None


def test_the_search_is_charged_and_the_key_goes_in_a_header_not_the_address(
    supabase: FakeSupabase, net: Net
) -> None:
    search("a private idea about cats")
    assert "POST /rest/v1/rpc/record_usage" in "\n".join(supabase.log)
    (charge,) = supabase.made("POST", "/rest/v1/rpc/record_usage")
    assert charge.body == {"kind": "paper_search", "amount": 1}
    assert all("oa-key" not in u for u in net.asked("api.openalex.org"))


def test_a_search_needs_between_3_and_200_characters(supabase: FakeSupabase, net: Net) -> None:
    assert _code(search("ab")) == "paper_query_invalid"
    assert _code(search("x" * 201)) == "paper_query_invalid"
    assert search("  abc  ").status_code == 200


def test_a_refused_query_costs_no_search(supabase: FakeSupabase, net: Net) -> None:
    search("ab")
    assert supabase.made("POST", "/rest/v1/rpc/record_usage") == []


def test_a_spent_allowance_is_its_own_refusal_and_no_source_is_asked(
    supabase: FakeSupabase, net: Net
) -> None:
    supabase.usage = Reply(429, {"code": "allowance_spent", "message": "x"})
    response = search()
    assert (response.status_code, _code(response)) == (429, "searches_spent")
    assert net.requests == []


def test_a_demo_session_may_search(supabase: FakeSupabase, net: Net) -> None:
    supabase.user = Reply(200, {"id": USER, "is_anonymous": True})
    assert search().status_code == 200


def test_a_search_without_a_session_is_refused(supabase: FakeSupabase, net: Net) -> None:
    response = client.get("/api/v1/papers/search", params={"q": "open access"})
    assert response.status_code == 401


@pytest.mark.parametrize(
    "failure", [FetchError("timeout"), Fetched(429), Fetched(503), Fetched(200, b"not json")]
)
def test_when_openalex_fails_arxiv_answers_and_the_answer_says_so(
    supabase: FakeSupabase, net: Net, failure: Fetched | FetchError
) -> None:
    net.openalex = failure
    body = search().json()
    assert (body["answered_by"], body["fell_back"]) == ("arxiv", True)
    assert [r["title"] for r in body["results"]] == ["An arXiv paper"]
    assert body["results"][0]["can_add"] is False  # arXiv's search says nothing of the licence


def test_when_every_source_fails_the_answer_says_so_plainly(
    supabase: FakeSupabase, net: Net
) -> None:
    net.openalex, net.arxiv = FetchError("down"), Fetched(500)
    response = search()
    assert (response.status_code, _code(response)) == (502, "sources_unavailable")


def test_a_line_at_the_source_that_is_too_long_counts_as_a_failure(
    supabase: FakeSupabase, net: Net
) -> None:
    supabase.turns = [Reply(200, None), Reply(200, 0)]  # openalex: refused; arxiv: go
    assert search().json()["answered_by"] == "arxiv"
    assert net.asked("api.openalex.org") == []


def test_the_turn_is_waited_for_before_the_call(
    supabase: FakeSupabase, net: Net, monkeypatch: pytest.MonkeyPatch
) -> None:
    waits: list[float] = []
    monkeypatch.setattr(find_papers.time, "sleep", waits.append)
    supabase.turns = [Reply(200, 250)]
    search()
    assert waits == [0.25]


# ── only papers I can add here ──────────────────────────────────────────────────────────────
def _openalex_filters(net: Net) -> list[str]:
    from urllib.parse import parse_qs, urlparse

    return [
        f
        for u in net.asked("api.openalex.org")
        for f in parse_qs(urlparse(u).query).get("filter", [])
    ]


def test_without_the_switch_openalex_gets_no_licence_filter(
    supabase: FakeSupabase, net: Net
) -> None:
    assert search().status_code == 200
    assert _openalex_filters(net) == []


def test_the_switch_asks_openalex_for_the_three_licences_on_the_content_copy(
    supabase: FakeSupabase, net: Net
) -> None:
    assert search(only_open="true").status_code == 200
    assert _openalex_filters(net) == ["best_oa_location.license:cc-by|cc-by-sa|cc0"]


def test_the_switch_has_its_own_cache_row_and_does_not_reuse_the_other(
    supabase: FakeSupabase, net: Net
) -> None:
    search("open access")
    again = search("open access", only_open="true").json()
    assert again["cached"] is False  # a different search
    assert len(supabase.cache) == 2
    assert search("open access", only_open="true").json()["cached"] is True


def test_the_switch_still_leaves_arxiv_papers_to_arxivs_own_record(
    supabase: FakeSupabase, net: Net
) -> None:
    net.openalex = Fetched(200, json.dumps({"results": [ARXIV_WORK]}).encode())
    (result,) = search(only_open="true").json()["results"]
    assert result["can_add"] is False and result["check_licence"] is True


# ── the one-click rule: the best open copy, not hosted on arXiv (owner, 2026-12-31) ─────────
NONEXCLUSIVE = oai("http://arxiv.org/licenses/nonexclusive-distrib/1.0/")
ACL_CASES = [
    pytest.param(ACL_ONE, "openalex:W4389519118", "aclanthology.org", id="first ACL paper"),
    pytest.param(ACL_TWO, "openalex:W4410705984", "aclanthology.org", id="second ACL paper"),
]


@pytest.mark.parametrize(("work", "result_id", "host"), ACL_CASES)
def test_a_paper_with_an_arxiv_preprint_but_a_best_copy_elsewhere_is_one_click(
    supabase: FakeSupabase, net: Net, work: dict[str, Any], result_id: str, host: str
) -> None:
    net.openalex = Fetched(200, json.dumps({"results": [work]}).encode())
    (shown,) = search().json()["results"]
    assert (shown["id"], shown["can_add"], shown["check_licence"], shown["licence"]) == (
        result_id,
        True,
        False,
        "cc-by",
    )
    assert shown["arxiv_id"] is not None  # it IS on arXiv; that is not what we would download


@pytest.mark.parametrize(("work", "result_id", "host"), ACL_CASES)
def test_adding_such_a_paper_stores_which_copy_it_was_and_never_asks_arxiv(
    supabase: FakeSupabase, net: Net, work: dict[str, Any], result_id: str, host: str
) -> None:
    supabase.papers = [
        {"id": "p", "status": "uploading", "storage_path": "x", "file_size_bytes": 1}
    ]
    net.work = Fetched(200, json.dumps(work).encode())
    net.oai = Fetched(200, NONEXCLUSIVE)  # what arXiv says about the preprint does not matter
    assert add(result_id).status_code == 201
    (insert,) = supabase.made("POST", "/rest/v1/papers")
    row = insert.body
    work_id = result_id.split(":")[1]
    assert (row["source"], row["licence"], row["copy_host"]) == ("openalex", "cc-by", host)
    assert row["source_url"] == f"https://openalex.org/{work_id}"
    assert net.asked("oaipmh.arxiv.org") == []
    assert len(net.asked("content.openalex.org")) == 1


def test_a_paper_whose_only_open_copy_is_on_arxiv_waits_for_arxivs_own_record(
    supabase: FakeSupabase, net: Net
) -> None:
    net.openalex = Fetched(200, json.dumps({"results": [ARXIV_ONLY]}).encode())
    (shown,) = search().json()["results"]
    assert (shown["can_add"], shown["check_licence"]) == (False, True)
    assert shown["id"] == "openalex:W4415152171"  # asked at arXiv with its arXiv id


def test_such_a_paper_is_added_from_arxiv_when_arxiv_allows_and_stores_arxiv_as_the_copy(
    supabase: FakeSupabase, net: Net
) -> None:
    supabase.papers = [
        {"id": "p", "status": "uploading", "storage_path": "x", "file_size_bytes": 1}
    ]
    net.work = Fetched(200, json.dumps(ARXIV_ONLY).encode())
    net.oai = Fetched(200, oai("http://creativecommons.org/licenses/by/4.0/"))
    assert add("openalex:W4415152171").status_code == 201
    (insert,) = supabase.made("POST", "/rest/v1/papers")
    row = insert.body
    assert (row["source"], row["licence"], row["copy_host"]) == ("arxiv", "cc-by", "arxiv.org")
    assert row["source_url"] == "https://arxiv.org/abs/2504.08748"
    assert net.asked("content.openalex.org") == []  # OpenAlex's copy was the arXiv one: not used


def test_such_a_paper_is_refused_when_arxiv_says_no_and_openalexs_word_does_not_help(
    supabase: FakeSupabase, net: Net
) -> None:
    net.work = Fetched(200, json.dumps(ARXIV_ONLY).encode())
    net.oai = Fetched(200, NONEXCLUSIVE)
    net.requests.clear()
    assert _code(add("openalex:W4415152171")) == "cannot_add_licence"
    assert net.asked("content.openalex.org") == []
    assert not any("arxiv.org/pdf" in u for u in net.requests)


def test_a_best_copy_on_an_arxiv_subdomain_is_still_arxivs(
    supabase: FakeSupabase, net: Net
) -> None:
    mirror = best_at("W9", "Mirror", "https://export.arxiv.org/pdf/2504.08748", arxiv="2504.08748")
    net.openalex = Fetched(200, json.dumps({"results": [mirror]}).encode())
    (shown,) = search().json()["results"]
    assert (shown["can_add"], shown["check_licence"]) == (False, True)


def test_a_best_copy_whose_host_is_unknown_is_treated_as_possibly_arxivs(
    supabase: FakeSupabase, net: Net
) -> None:
    unknown = {**ACL_ONE, "best_oa_location": {"license": "cc-by"}}  # no address at all
    net.openalex = Fetched(200, json.dumps({"results": [unknown]}).encode())
    (shown,) = search().json()["results"]
    assert (shown["can_add"], shown["check_licence"]) == (False, True)


def test_a_best_copy_elsewhere_with_a_licence_that_does_not_allow_a_copy_is_neither(
    supabase: FakeSupabase, net: Net
) -> None:
    nc = best_at(
        "W5", "NC", "https://aclanthology.org/x.pdf", licence="cc-by-nc", arxiv="2305.06983"
    )
    net.openalex = Fetched(200, json.dumps({"results": [nc]}).encode())
    (shown,) = search().json()["results"]
    assert (shown["can_add"], shown["check_licence"]) == (False, False)


def test_without_the_openalex_key_a_best_copy_elsewhere_falls_back_to_arxivs_record(
    supabase: FakeSupabase, net: Net, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(find_papers.OPENALEX_KEY_ENV)
    net.work = Fetched(200, json.dumps(ACL_ONE).encode())
    net.oai = Fetched(200, NONEXCLUSIVE)
    assert _code(add("openalex:W4389519118")) == "cannot_add_licence"
    assert net.asked("content.openalex.org") == []


def test_a_paper_not_on_arxiv_keeps_working_as_before_and_records_its_host(
    supabase: FakeSupabase, net: Net
) -> None:
    supabase.papers = [
        {"id": "p", "status": "uploading", "storage_path": "x", "file_size_bytes": 1}
    ]
    plain = best_at("W2741809807", "The state of OA", "https://peerj.com/articles/4375.pdf")
    net.work = Fetched(200, json.dumps(plain).encode())
    assert add().status_code == 201
    (insert,) = supabase.made("POST", "/rest/v1/papers")
    assert insert.body["copy_host"] == "peerj.com" and insert.body["source"] == "openalex"


def test_a_paper_not_on_arxiv_whose_host_is_unknown_is_stored_with_openalex_as_the_host(
    supabase: FakeSupabase, net: Net
) -> None:
    supabase.papers = [
        {"id": "p", "status": "uploading", "storage_path": "x", "file_size_bytes": 1}
    ]
    assert add().status_code == 201  # the default WORK has no address in its best location
    assert supabase.made("POST", "/rest/v1/papers")[0].body["copy_host"] == "openalex.org"


# ── cache ───────────────────────────────────────────────────────────────────────────────────
def test_the_second_search_for_the_same_words_comes_from_the_cache_and_still_counts(
    supabase: FakeSupabase, net: Net
) -> None:
    search("Open   Access")
    first = len(net.requests)
    again = search("open access").json()
    assert again["cached"] is True and len(net.requests) == first
    assert len(supabase.made("POST", "/rest/v1/rpc/record_usage")) == 2


def test_a_cache_row_holds_no_student_id_and_no_in_topic_mark(
    supabase: FakeSupabase, net: Net
) -> None:
    search()
    (row,) = supabase.cache.values()
    assert USER not in json.dumps(row) and "in_topic" not in json.dumps(row)
    assert len(row["signature"]) == 64


def test_the_cache_is_asked_only_for_rows_from_the_last_day(
    supabase: FakeSupabase, net: Net
) -> None:
    from datetime import UTC, datetime, timedelta

    search()
    (read,) = supabase.made("GET", "/rest/v1/paper_search_cache")
    cutoff = datetime.fromisoformat(read.query["fetched_at"].removeprefix("gt."))
    assert (
        timedelta(hours=23, minutes=50)
        < datetime.now(UTC) - cutoff
        < timedelta(hours=24, minutes=1)
    )


def test_a_cache_row_with_a_wrong_signature_is_ignored_and_not_believed(
    supabase: FakeSupabase, net: Net
) -> None:
    search()
    (key,) = supabase.cache
    supabase.cache[key]["results"][0]["title"] = "Poisoned"
    body = search().json()
    assert body["cached"] is False
    assert "Poisoned" not in json.dumps(body)


def test_a_poisoned_row_cannot_plant_a_link_even_with_a_valid_looking_shape(
    supabase: FakeSupabase, net: Net
) -> None:
    from litlens_core.papers import sign

    data = [
        {"title": "Evil", "authors": [], "routes": [["openalex", "https://evil.example/x", None]]}
    ]
    supabase.cache[("openalex", "open access")] = {
        "results": data,
        "signature": sign(SECRET, "openalex", "open access", data),
    }
    assert search().json()["cached"] is False  # signed but not a valid shape: rejected


def test_a_row_in_the_cache_is_not_used_when_the_server_has_no_secret_to_check_it_with(
    supabase: FakeSupabase, net: Net, monkeypatch: pytest.MonkeyPatch
) -> None:
    search()
    monkeypatch.delenv(find_papers.CACHE_SECRET_ENV)
    assert search().json()["cached"] is False


def test_without_a_cache_secret_nothing_is_cached(
    supabase: FakeSupabase, net: Net, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(find_papers.CACHE_SECRET_ENV)
    search()
    assert supabase.cache == {}
    assert search().json()["cached"] is False


# ── already in the topic ────────────────────────────────────────────────────────────────────
def test_a_paper_already_in_the_topic_is_marked_and_cannot_be_added_again(
    supabase: FakeSupabase, net: Net
) -> None:
    supabase.held = [{"title": "x", "year": None, "doi": "10.7717/peerj.4375", "arxiv_id": None}]
    body = search(topic=COLLECTION).json()
    first = next(r for r in body["results"] if r["title"] == "The state of OA")
    assert first["in_topic"] is True and first["can_add"] is False


# ── similar papers ──────────────────────────────────────────────────────────────────────────
PAPER = "33333333-3333-3333-3333-333333333333"


def similar() -> Any:
    return client.get(f"/api/v1/papers/{PAPER}/similar", headers=AUTH)


SIMILAR_HITS = {
    "results": [
        {**WORK, "id": "https://openalex.org/W9", "title": "A neighbour", "doi": None},
        # The paper itself, found again: once under its own id with another title and year ...
        {**WORK, "title": "The preprint of it", "publication_year": 2017},
        # ... and once as a second record, whose title differs only in case and punctuation.
        {
            **WORK,
            "id": "https://openalex.org/W10",
            "title": "THE STATE of OA!",
            "publication_year": 2019,
            "doi": None,
        },
        {**WORK, "id": "https://openalex.org/W11", "title": "Another neighbour", "doi": None},
    ]
}


def own_paper(
    supabase: FakeSupabase, doi: str | None = "10.7717/peerj.4375", arxiv: str | None = None
) -> None:
    supabase.identity = [{"id": PAPER, "doi": doi, "arxiv_id": arxiv}]


def test_similar_papers_look_the_paper_up_free_then_search_by_its_title_and_abstract(
    supabase: FakeSupabase, net: Net
) -> None:
    own_paper(supabase, arxiv="2001.00001")
    net.openalex = Fetched(200, json.dumps(SIMILAR_HITS).encode())
    response = similar()
    assert response.status_code == 200, response.text
    assert response.json()["answered_by"] == "openalex"
    lookup, search_url = net.asked("api.openalex.org")
    # The arXiv DOI first (a paper's own DOI can be a template's placeholder), then by meaning.
    assert "/works/doi:10.48550/arxiv.2001.00001?" in lookup
    assert "search.semantic=The+state+of+OA.+We+study" in search_url
    assert "oa-key" not in lookup + search_url  # the key goes in a header


def test_a_paper_is_not_its_own_neighbour_by_id_or_by_title_and_ten_at_most(
    supabase: FakeSupabase, net: Net
) -> None:
    own_paper(supabase)
    net.openalex = Fetched(200, json.dumps(SIMILAR_HITS).encode())
    titles = [r["title"] for r in similar().json()["results"]]
    assert titles == ["A neighbour", "Another neighbour"]
    many = [
        {**WORK, "id": f"https://openalex.org/W{i}", "title": f"T{i}", "doi": None}
        for i in range(100, 112)
    ]
    net.openalex = Fetched(200, json.dumps({"results": many}).encode())
    assert len(similar().json()["results"]) == 10


def test_a_similar_search_is_charged_like_any_search_after_the_free_lookup(
    supabase: FakeSupabase, net: Net
) -> None:
    own_paper(supabase)
    similar()
    (charge,) = supabase.made("POST", "/rest/v1/rpc/record_usage")
    assert charge.body == {"kind": "paper_search", "amount": 1}
    first_lookup = next(i for i, u in enumerate(net.requests) if "/works/doi:" in u)
    assert first_lookup == 0  # the lookup came before the charge was needed by the search


def test_a_paper_openalex_does_not_know_is_unavailable_and_costs_nothing(
    supabase: FakeSupabase, net: Net
) -> None:
    own_paper(supabase, arxiv="2001.00001")
    net.work = Fetched(404, b"{}")
    assert _code(similar()) == "similar_unavailable"
    assert supabase.made("POST", "/rest/v1/rpc/record_usage") == []
    # Both the arXiv DOI and the paper's own DOI were tried, and no search was made.
    assert len(net.asked("api.openalex.org")) == 2
    assert all("/works/doi:" in u for u in net.asked("api.openalex.org"))


def test_a_spent_openalex_budget_makes_similar_papers_unavailable_not_broken(
    supabase: FakeSupabase, net: Net
) -> None:
    own_paper(supabase)
    for status in (402, 429):
        net.work = Fetched(status, b"{}")
        assert _code(similar()) == "similar_unavailable"
    net.work = None
    net.openalex = Fetched(429, b"{}")  # spent between the lookup and the search
    assert _code(similar()) == "similar_unavailable"


def test_openalex_being_down_is_a_retry_later_not_unavailable(
    supabase: FakeSupabase, net: Net
) -> None:
    own_paper(supabase)
    net.work = Fetched(503, b"{}")
    assert _code(similar()) == "sources_unavailable"
    net.work = None
    net.openalex = Fetched(500, b"{}")
    assert _code(similar()) == "sources_unavailable"


def test_a_paper_without_a_title_has_nothing_to_search_by(supabase: FakeSupabase, net: Net) -> None:
    own_paper(supabase)
    net.work = Fetched(200, json.dumps({**WORK, "title": None, "display_name": None}).encode())
    assert _code(similar()) == "similar_unavailable"
    assert supabase.made("POST", "/rest/v1/rpc/record_usage") == []


def test_the_meaning_search_waits_on_its_own_line_of_one_a_second(
    supabase: FakeSupabase, net: Net
) -> None:
    own_paper(supabase)
    similar()
    turns = [c.body["wanted"] for c in supabase.made("POST", "/rest/v1/rpc/take_source_turn")]
    assert turns == ["openalex", "openalex_semantic"]


def test_the_search_text_is_cut_to_what_openalex_takes() -> None:
    from app.paper_sources import SEMANTIC_CHARS, semantic_query
    from litlens_core.papers import PaperResult

    long = PaperResult(title="T", abstract="word " * 1000)
    assert SEMANTIC_CHARS == 1_400  # OpenAlex refuses more than 1,500 without a paid plan
    assert len(semantic_query(long) or "") == 1_400
    assert semantic_query(PaperResult(title=None, abstract="x")) is None
    assert semantic_query(PaperResult(title="Only a title")) == "Only a title."


@pytest.mark.parametrize(
    ("doi", "arxiv", "expected"),
    [
        (None, "2001.00001", ["10.48550/arxiv.2001.00001"]),
        ("10.1145/ABC.1", None, ["10.1145/abc.1"]),
        (
            "10.7717/PeerJ.4375",
            "hep-th/9901001",
            ["10.48550/arxiv.hep-th/9901001", "10.7717/peerj.4375"],
        ),
        ("not a doi", "bad id", []),
        ("10.7717/x\n&api_key=1", None, []),
        (None, None, []),
    ],
)
def test_only_well_formed_ids_from_our_own_record_are_ever_looked_up(
    doi: str | None, arxiv: str | None, expected: list[str]
) -> None:
    from app.paper_sources import similar_candidates

    assert similar_candidates(doi, arxiv) == expected


def test_similar_needs_an_identifier_and_the_callers_own_paper(
    supabase: FakeSupabase, net: Net
) -> None:
    assert _code(similar()) == "paper_not_found"
    own_paper(supabase, doi=None)
    assert _code(similar()) == "similar_unavailable"
    assert net.asked("api.openalex.org") == []


def test_similar_papers_are_not_for_demo_sessions(supabase: FakeSupabase, net: Net) -> None:
    supabase.user = Reply(200, {"id": USER, "is_anonymous": True})
    assert _code(similar()) == "anonymous_not_allowed"


# ── adding ──────────────────────────────────────────────────────────────────────────────────
def add(result: str = "openalex:W2741809807", **extra: str) -> Any:
    return client.post("/api/v1/papers/add", json={"result_id": result, **extra}, headers=AUTH)


def test_adding_downloads_stores_and_completes_with_the_students_own_token(
    supabase: FakeSupabase, net: Net
) -> None:
    supabase.papers = [
        {"id": "p", "status": "uploading", "storage_path": "x", "file_size_bytes": 1}
    ]
    response = add()
    assert response.status_code == 201, response.text
    (insert,) = supabase.made("POST", "/rest/v1/papers")
    row = insert.body
    assert row["licence"] == "cc-by" and row["source"] == "openalex"
    assert row["source_url"] == "https://openalex.org/W2741809807"
    assert row["file_size_bytes"] == len(PDF) and row["status"] == "uploading"
    assert row["title"] == "The state of OA" and row["year"] == 2018
    assert row["metadata_sources"] == {
        "title": "openalex",
        "year": "openalex",
        "doi": "openalex",
        "authors": "openalex",
    }
    assert row["authors"] == [{"family": "Author", "given": "Ann", "full": "Ann Author"}]
    (put,) = supabase.made("PUT", "/storage/v1/object/upload/sign/")
    assert put.body == PDF and put.headers["Authorization"] == "Bearer header.payload.signature"
    assert net.asked("content.openalex.org") != []


def test_a_demo_session_cannot_add(supabase: FakeSupabase, net: Net) -> None:
    supabase.user = Reply(200, {"id": USER, "is_anonymous": True})
    assert _code(add()) == "anonymous_not_allowed"
    assert net.requests == []


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "W1",
        "openalex:",
        "openalex:W1/../x",
        "https://evil.example/a.pdf",
        "openalex:https://evil.example/W1",
        "pubmed:12",
        "arxiv:../x",
    ],
)
def test_a_made_up_result_id_is_refused_before_anything_is_fetched(
    supabase: FakeSupabase, net: Net, bad: str
) -> None:
    assert _code(add(bad)) == "result_unknown"
    assert net.requests == []


def test_a_result_the_source_no_longer_has_is_unknown(supabase: FakeSupabase, net: Net) -> None:
    net.work = Fetched(200, json.dumps({"id": "https://evil.example/W1"}).encode())
    assert _code(add()) == "result_unknown"


@pytest.mark.parametrize("licence", ["cc-by-nc", "cc-by-nd", "cc-by-nc-sa", "other-oa", None])
def test_a_licence_that_is_not_cc_by_cc_by_sa_or_cc0_gives_no_download(
    supabase: FakeSupabase, net: Net, licence: str | None
) -> None:
    net.work = Fetched(200, json.dumps({**WORK, "best_oa_location": {"license": licence}}).encode())
    assert _code(add()) == "cannot_add_licence"
    assert net.asked("content.openalex.org") == []
    assert supabase.made("POST", "/rest/v1/papers") == []


@pytest.mark.parametrize("licence", ["cc-by", "cc-by-sa", "cc0"])
def test_the_three_licences_that_allow_a_copy_may_be_added(
    supabase: FakeSupabase, net: Net, licence: str
) -> None:
    supabase.papers = [
        {"id": "p", "status": "uploading", "storage_path": "x", "file_size_bytes": 1}
    ]
    net.work = Fetched(200, json.dumps({**WORK, "best_oa_location": {"license": licence}}).encode())
    assert add().status_code == 201


def test_an_openalex_paper_without_a_pdf_in_the_content_service_is_not_added(
    supabase: FakeSupabase, net: Net
) -> None:
    net.work = Fetched(200, json.dumps({**WORK, "has_content": {"pdf": False}}).encode())
    assert _code(add()) == "cannot_add_licence"


def test_without_an_openalex_key_the_content_service_is_not_used(
    supabase: FakeSupabase, net: Net, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(find_papers.OPENALEX_KEY_ENV)
    assert _code(add()) == "cannot_add_licence"
    assert net.asked("content.openalex.org") == []


def test_an_arxiv_copy_is_added_only_when_arxivs_own_record_allows_it(
    supabase: FakeSupabase, net: Net
) -> None:
    supabase.papers = [
        {"id": "p", "status": "uploading", "storage_path": "x", "file_size_bytes": 1}
    ]
    net.work = Fetched(200, json.dumps(ARXIV_WORK).encode())
    assert add("openalex:W8").status_code == 201
    assert net.asked("arxiv.org/pdf") != [] or any("arxiv.org/pdf" in u for u in net.requests)
    assert net.asked("content.openalex.org") == []  # arXiv's record decided, not OpenAlex's


@pytest.mark.parametrize(
    "arxiv_says",
    [
        "http://creativecommons.org/licenses/by-nc/4.0/",
        "http://arxiv.org/licenses/nonexclusive-distrib/1.0/",
        "",
    ],
)
def test_arxivs_own_record_beats_openalexs_claim_even_with_the_content_key(
    supabase: FakeSupabase, net: Net, arxiv_says: str
) -> None:
    """OpenAlex says CC BY, arXiv says otherwise: no copy at all, not even OpenAlex's own (its
    claim for the same paper is the one arXiv contradicts). Seen for real on 2026-12-30: of six
    arXiv papers OpenAlex called CC BY, arXiv agreed on two."""
    net.work = Fetched(200, json.dumps(ARXIV_WORK).encode())
    net.oai = Fetched(200, oai(arxiv_says))
    net.requests.clear()
    assert _code(add("openalex:W8")) == "cannot_add_licence"
    assert not any("arxiv.org/pdf" in u for u in net.requests)
    assert net.asked("content.openalex.org") == []


def test_a_search_result_on_arxiv_waits_for_arxivs_own_licence_before_it_can_be_added(
    supabase: FakeSupabase, net: Net
) -> None:
    net.openalex = Fetched(200, json.dumps({"results": [ARXIV_WORK, WORK]}).encode())
    by_id = {r["id"]: r for r in search().json()["results"]}
    on_arxiv = by_id["openalex:W8"]
    assert (on_arxiv["can_add"], on_arxiv["check_licence"]) == (False, True)
    assert on_arxiv["arxiv_id"] == "2001.00001"
    plain = by_id["openalex:W2741809807"]
    assert (plain["can_add"], plain["check_licence"]) == (True, False)


def check(result: str) -> Any:
    return client.get("/api/v1/papers/check-licence", params={"result": result}, headers=AUTH)


@pytest.mark.parametrize(
    ("says", "licence", "allowed"),
    [
        ("http://creativecommons.org/licenses/by/4.0/", "cc-by", True),
        ("http://creativecommons.org/publicdomain/zero/1.0/", "cc0", True),
        ("http://creativecommons.org/licenses/by-nc/4.0/", "cc-by-nc", False),
        ("http://arxiv.org/licenses/nonexclusive-distrib/1.0/", "arxiv-nonexclusive", False),
        ("", None, False),
    ],
)
def test_the_licence_check_reports_arxivs_own_record(
    supabase: FakeSupabase, net: Net, says: str, licence: str | None, allowed: bool
) -> None:
    net.oai = Fetched(200, oai(says))
    response = check("arxiv:2001.00001")
    assert response.status_code == 200, response.text
    assert response.json() == {"can_add": allowed, "licence": licence}


def test_a_licence_is_asked_of_arxiv_once_a_day(supabase: FakeSupabase, net: Net) -> None:
    check("arxiv:2001.00001")
    first = len(net.asked("oaipmh.arxiv.org"))
    assert check("arxiv:2001.00001").json()["can_add"] is True
    assert len(net.asked("oaipmh.arxiv.org")) == first == 1


@pytest.mark.parametrize("bad", ["openalex:W1", "arxiv:../x", "", "arxiv:"])
def test_the_licence_check_takes_only_an_arxiv_id(
    supabase: FakeSupabase, net: Net, bad: str
) -> None:
    assert _code(check(bad)) == "result_unknown"
    assert net.requests == []


def test_the_licence_check_is_for_signed_in_users_and_says_when_arxiv_is_down(
    supabase: FakeSupabase, net: Net
) -> None:
    net.oai = FetchError("down")
    assert _code(check("arxiv:2001.00001")) == "sources_unavailable"
    supabase.user = Reply(200, {"id": USER, "is_anonymous": True})
    assert _code(check("arxiv:2001.00001")) == "anonymous_not_allowed"


@pytest.mark.parametrize(
    "answer",
    [
        [Fetched(200, b"<html>not a pdf</html>")],  # not a PDF
        [Fetched(200, b"")],
        [FetchError("too big")],
        [TooLargeError("too big")],
        [Fetched(404)],
        [Fetched(302, b"", "https://evil.example/x.pdf")],  # redirect to another host
        [Fetched(302, b"", "http://content.openalex.org/x")],  # downgrade to http
        [Fetched(302, b"", "https://content.openalex.org.evil.example/x")],
        [Fetched(302, b"", None)],
    ],
)
def test_a_download_that_breaks_a_rule_stores_nothing_and_says_so(
    supabase: FakeSupabase, net: Net, answer: list[Fetched | FetchError]
) -> None:
    net.pdf = list(answer)
    response = add()
    assert (response.status_code, _code(response)) == (502, "download_failed")
    assert supabase.made("POST", "/rest/v1/papers") == []
    assert supabase.made("PUT", "/storage/") == []


@pytest.mark.parametrize(
    "url",
    ["https://evil.example/a.pdf", "http://arxiv.org/pdf/1", "https://arxiv.org.evil.example/x"],
)
def test_the_first_address_is_checked_before_anything_is_fetched(url: str, net: Net) -> None:
    from fastapi import HTTPException

    with pytest.raises(HTTPException):
        find_papers.download(url, net)
    assert net.requests == []


def test_a_redirect_that_stays_on_the_list_is_followed_but_not_forever(
    supabase: FakeSupabase, net: Net
) -> None:
    supabase.papers = [
        {"id": "p", "status": "uploading", "storage_path": "x", "file_size_bytes": 1}
    ]
    net.pdf = [Fetched(302, b"", "https://arxiv.org/pdf/2001.00001"), Fetched(200, PDF)]
    assert add().status_code == 201
    net.pdf = [Fetched(302, b"", "/again")] * 6
    assert _code(add()) == "download_failed"


def test_the_download_is_given_a_20_mib_limit(
    supabase: FakeSupabase, net: Net, monkeypatch: pytest.MonkeyPatch
) -> None:
    limits: list[int] = []
    original = net.__call__

    def spy(
        method: str, url: str, headers: Mapping[str, str], timeout: float, limit: int
    ) -> Fetched:
        limits.append(limit)
        return original(method, url, headers, timeout, limit)

    find_papers.http_fetch = spy  # type: ignore[assignment]
    add()
    assert 20 * 1024 * 1024 in limits


def test_a_full_library_stops_the_add_before_any_download(supabase: FakeSupabase, net: Net) -> None:
    supabase.papers = [
        {"id": str(i), "file_size_bytes": 1, "storage_path": f"{USER}/{i}.pdf", "status": "ready"}
        for i in range(30)
    ]
    assert _code(add()) == "paper_limit_reached"
    assert net.requests == []


def test_a_refusal_by_the_database_leaves_no_paper(supabase: FakeSupabase, net: Net) -> None:
    supabase.insert = Reply(409, {"message": "student_limit_reached"})
    assert _code(add()) == "student_limit_reached"
    assert supabase.made("PUT", "/storage/") == []


def test_a_failed_store_removes_the_new_paper(supabase: FakeSupabase, net: Net) -> None:
    supabase.stored = Reply(500)
    assert add().status_code == 502
    assert supabase.made("DELETE", "/rest/v1/papers") != []


def test_a_topic_that_is_not_the_students_is_refused(supabase: FakeSupabase, net: Net) -> None:
    supabase.collections = []
    assert _code(add(topic_id="44444444-4444-4444-4444-444444444444")) == "topic_not_found"
    assert net.requests == []


# ── the error table ─────────────────────────────────────────────────────────────────────────
def test_every_new_code_has_a_status_and_a_sentence() -> None:
    for code in (
        "paper_query_invalid",
        "searches_spent",
        "sources_unavailable",
        "result_unknown",
        "cannot_add_licence",
        "download_failed",
        "similar_unavailable",
    ):
        assert code in all_codes() and code in ERRORS


def test_no_url_with_a_key_is_ever_logged(
    supabase: FakeSupabase, net: Net, caplog: pytest.LogCaptureFixture
) -> None:
    net.openalex = FetchError("down")
    with caplog.at_level("DEBUG"):
        search("my secret topic idea")
    text = caplog.text
    assert "my secret topic idea" not in text and "oa-key" not in text


def test_the_first_check_of_unused_names() -> None:
    assert URL and ANON_KEY
