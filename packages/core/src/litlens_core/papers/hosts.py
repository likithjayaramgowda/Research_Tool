"""Where a PDF may come from, and what a download must be (D44). The browser never sends a link:
it sends a result id, the server looks up the record, and only an address built here is fetched.
"""

from __future__ import annotations

import ipaddress
from urllib.parse import urlsplit

#: The only hosts a PDF is fetched from: arXiv, and OpenAlex's content service.
PDF_HOSTS = frozenset({"arxiv.org", "export.arxiv.org", "content.openalex.org"})
#: The most a PDF may be, as for uploads (20 MiB).
MAX_PDF_BYTES = 20 * 1024 * 1024
#: Redirects followed, each one checked like the first address.
MAX_HOPS = 3


def check_pdf_url(url: str) -> str | None:
    """None if the address may be fetched; otherwise why not."""
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return "not a valid address"
    if parts.scheme != "https":
        return "not https"
    if parts.username or parts.password:
        return "has a user name or password"
    if port not in (None, 443):
        return "not the standard port"
    host = (parts.hostname or "").lower()
    if host not in PDF_HOSTS:
        return "host not on the list"
    return None


def check_hop(current: str, location: str) -> str | None:
    """A redirect from `current` to `location`: None if the new address is as good as a first one.
    A relative location is read against the current address."""
    from urllib.parse import urljoin

    return check_pdf_url(urljoin(current, location))


def is_public_address(address: str) -> bool:
    """False for an address that is private, loopback, link-local, reserved or not an address."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast


def looks_like_pdf(first_bytes: bytes) -> bool:
    """A PDF starts with "%PDF-" (a few bytes of junk before it are allowed, as readers allow)."""
    return b"%PDF-" in first_bytes[:1024]
