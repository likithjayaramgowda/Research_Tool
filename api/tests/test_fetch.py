"""The safe fetcher (D44): addresses it must refuse, and limits it must hold."""

from __future__ import annotations

import pytest

from app import fetch
from app.fetch import FetchError, TooLargeError, http_fetch


def public(_host: str, _port: int) -> list[str]:
    return ["93.184.216.34"]


@pytest.mark.parametrize(
    "url",
    [
        "http://export.arxiv.org/x",
        "https://user:pw@arxiv.org/x",
        "https://arxiv.org:8443/x",
        "ftp://arxiv.org/x",
        "https:///x",
        "https://arxiv.org:99999999/x",
    ],
)
def test_only_plain_https_addresses_are_fetched(url: str) -> None:
    with pytest.raises(FetchError):
        http_fetch("GET", url, {}, 1.0, 100, public)


@pytest.mark.parametrize(
    "answer",
    [
        ["127.0.0.1"],
        ["10.0.0.5"],
        ["169.254.169.254"],
        ["::1"],
        ["93.184.216.34", "192.168.1.1"],
        [],
    ],
)
def test_a_host_that_resolves_to_a_private_address_is_refused(answer: list[str]) -> None:
    with pytest.raises(FetchError, match="public address"):
        http_fetch("GET", "https://arxiv.org/pdf/1", {}, 1.0, 100, lambda _h, _p: answer)


class FakeResponse:
    def __init__(self, status: int, body: bytes, headers: dict[str, str]) -> None:
        self.status, self._body, self._headers = status, body, headers

    def getheader(self, name: str) -> str | None:
        return self._headers.get(name)

    def read(self, amount: int) -> bytes:
        return self._body[:amount]


class FakeConnection:
    sent: list[tuple[str, str]] = []
    answer = FakeResponse(200, b"%PDF-1.7 hello", {})

    def __init__(self, host: str, address: str, timeout: float) -> None:
        self.host, self.address = host, address

    def request(self, method: str, path: str, headers: dict[str, str]) -> None:
        FakeConnection.sent.append((method, path))

    def getresponse(self) -> FakeResponse:
        return FakeConnection.answer

    def close(self) -> None:
        pass


@pytest.fixture(autouse=True)
def fake_connection(monkeypatch: pytest.MonkeyPatch) -> None:
    FakeConnection.sent = []
    monkeypatch.setattr(fetch, "_Pinned", FakeConnection)


def test_a_good_answer_comes_back_with_its_status_and_location() -> None:
    FakeConnection.answer = FakeResponse(302, b"", {"Location": "https://arxiv.org/y"})
    got = http_fetch("GET", "https://arxiv.org/a?x=1", {}, 1.0, 100, public)
    assert (got.status, got.location) == (302, "https://arxiv.org/y")
    assert FakeConnection.sent == [("GET", "/a?x=1")]


def test_an_answer_longer_than_allowed_is_refused_by_its_header_or_by_its_length() -> None:
    FakeConnection.answer = FakeResponse(200, b"x" * 10, {"Content-Length": "999"})
    with pytest.raises(TooLargeError):
        http_fetch("GET", "https://arxiv.org/a", {}, 1.0, 100, public)
    FakeConnection.answer = FakeResponse(200, b"x" * 101, {})
    with pytest.raises(TooLargeError):
        http_fetch("GET", "https://arxiv.org/a", {}, 1.0, 100, public)
    FakeConnection.answer = FakeResponse(200, b"x" * 100, {})
    assert len(http_fetch("GET", "https://arxiv.org/a", {}, 1.0, 100, public).body) == 100


def test_a_head_request_reads_no_body_but_reports_the_length() -> None:
    FakeConnection.answer = FakeResponse(200, b"x" * 50, {"Content-Length": "5000000"})
    got = http_fetch("HEAD", "https://arxiv.org/a", {}, 1.0, 100, public)
    assert (got.body, got.content_length) == (b"", 5_000_000)


def test_resolve_addresses_names_a_missing_host_without_the_host() -> None:
    with pytest.raises(FetchError) as error:
        fetch.resolve_addresses("no-such-host.invalid", 443)
    assert "invalid" not in str(error.value)
