"""The thin Supabase client, against a real local HTTP server (no Supabase needed)."""

import json
import threading
from collections.abc import Iterator, Mapping
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import pytest

from app import questions
from app.supabase import Connection, Reply, SupabaseError, UserSupabase, error_message

SEEN: list[tuple[str, int]] = []


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self) -> None:
        SEEN.append((self.path, self.client_address[1]))
        body = b"not json" if self.path == "/text" else json.dumps([{"id": 1}]).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.fixture
def url() -> Iterator[str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    SEEN.clear()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def test_one_connection_serves_several_calls(url: str) -> None:
    connection = Connection(url)
    assert connection.send("GET", "/a", {}, None) == Reply(200, [{"id": 1}])
    assert connection.send("GET", "/text", {}, None) == Reply(200, None)
    connection.close()
    assert [path for path, _ in SEEN] == ["/a", "/text"]
    assert len({port for _, port in SEEN}) == 1  # the same TCP connection, reused


def test_an_unreachable_host_is_a_supabase_error() -> None:
    with pytest.raises(SupabaseError):
        Connection("http://127.0.0.1:1").send("GET", "/", {}, None)


def test_error_message() -> None:
    assert error_message(Reply(409, {"message": "why"})) == "why"
    assert error_message(Reply(409, None)) == ""


def _answering(reply: Reply) -> UserSupabase:
    def send(method: str, path: str, headers: Mapping[str, str], body: bytes | None) -> Reply:
        return reply

    return UserSupabase("https://x", "k", "t", send)


@pytest.mark.parametrize("reply", [Reply(500, []), Reply(200, {}), Reply(200, None)])
def test_anything_but_a_list_of_rows_is_an_error(reply: Reply) -> None:
    db = _answering(reply)
    with pytest.raises(SupabaseError):
        db.own_papers("u")


@pytest.mark.parametrize("reply", [Reply(500), Reply(200, {}), Reply(200, [])])
def test_an_unreadable_auth_answer_is_an_error(reply: Reply) -> None:
    db = _answering(reply)
    with pytest.raises(SupabaseError):
        db.user()


def test_the_passage_query_asks_for_every_paper_field_the_answer_sends() -> None:
    """A column left out of the select would reach the web as "missing", with no error."""
    asked: list[str] = []

    def send(method: str, path: str, headers: Mapping[str, str], body: bytes | None) -> Reply:
        asked.append(path)
        return Reply(200, [])

    UserSupabase("http://x", "anon", "token", send).chunks_with_papers(["c1"])
    (select,) = parse_qs(urlsplit(asked[0]).query)["select"]
    columns = select.split("papers(")[1].rstrip(")").split(",")
    sent = questions._paper({"id": "p"})  # pyright: ignore[reportPrivateUsage]
    assert set(sent) <= set(columns)
