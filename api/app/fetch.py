"""The one way this API fetches from other websites (D44): safe by construction.

Standard library only. Every fetch:
  * is https, on the standard port, with no user name in the address;
  * resolves the host itself, refuses any answer that is not a public address, and then connects
    to the address it checked (so a second look-up cannot hand back a different one);
  * never follows a redirect (the caller decides, and checks each new address like the first);
  * stops reading at `max_bytes` and says so, instead of filling memory.
"""

from __future__ import annotations

import http.client
import socket
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from urllib.parse import urlsplit

from litlens_core.papers import is_public_address

Resolve = Callable[[str, int], list[str]]


class FetchError(Exception):
    """The fetch could not be made or was refused. The message never holds a URL (it may carry a
    key) or the student's search text."""


class TooLargeError(FetchError):
    """The answer was longer than the caller allowed."""


@dataclass(frozen=True)
class Fetched:
    status: int
    body: bytes = b""
    location: str | None = None
    content_length: int | None = None


Fetch = Callable[[str, str, Mapping[str, str], float, int], Fetched]
"""(method, url, headers, timeout seconds, most bytes) -> what came back."""


def resolve_addresses(host: str, port: int) -> list[str]:
    try:
        found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as error:
        raise FetchError("the host could not be found") from error
    return sorted({str(item[4][0]) for item in found})


class _Pinned(http.client.HTTPSConnection):
    """An https connection that goes to one given address but still checks the host's name."""

    def __init__(self, host: str, address: str, timeout: float) -> None:
        super().__init__(host, timeout=timeout)
        self._address = address

    def connect(self) -> None:
        sock = socket.create_connection((self._address, self.port), self.timeout)
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)  # type: ignore[attr-defined]


def http_fetch(
    method: str,
    url: str,
    headers: Mapping[str, str],
    timeout: float,
    max_bytes: int,
    resolve: Resolve = resolve_addresses,
) -> Fetched:
    try:
        parts = urlsplit(url)
        port = parts.port or 443
    except ValueError as error:
        raise FetchError("not a valid address") from error
    host = parts.hostname or ""
    if parts.scheme != "https" or port != 443 or parts.username or parts.password or not host:
        raise FetchError("only plain https addresses are fetched")
    addresses = resolve(host, port)
    if not addresses or not all(is_public_address(a) for a in addresses):
        raise FetchError("the host does not resolve to a public address")
    path = parts.path or "/"
    if parts.query:
        path += f"?{parts.query}"
    connection = _Pinned(host, addresses[0], timeout)
    try:
        connection.request(method, path, headers={"User-Agent": "LitLens/0.1", **headers})
        response = connection.getresponse()
        length = response.getheader("Content-Length")
        declared = int(length) if length and length.isdigit() else None
        if method == "HEAD":
            body = b""
        else:
            if declared is not None and declared > max_bytes:
                raise TooLargeError("the answer is larger than allowed")
            body = response.read(max_bytes + 1)
            if len(body) > max_bytes:
                raise TooLargeError("the answer is larger than allowed")
        return Fetched(response.status, body, response.getheader("Location"), declared)
    except (OSError, http.client.HTTPException) as error:
        raise FetchError("the request failed") from error
    finally:
        connection.close()
