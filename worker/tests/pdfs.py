"""Tiny PDFs made on the spot for tests: no large files in the repository, no extra library.

    uv run python worker/tests/pdfs.py normal out.pdf     # also: scanned, long, encrypted

The encrypted one uses PDF's oldest scheme (40-bit RC4), which is enough to need a password.
"""

from __future__ import annotations

import hashlib
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

WIDTH, HEIGHT = 612, 792
# The 32 bytes the PDF specification pads passwords with.
_PAD = bytes.fromhex("28bf4e5e4e758a4164004e56fffa01082e2e00b6d0683e802f0ca9fe6453697a")


@dataclass(frozen=True)
class Line:
    text: str
    y: float
    size: float = 10
    x: float = 72


def paragraph(top: float, sentences: Sequence[str], size: float = 10) -> list[Line]:
    return [Line(text, top - i * size * 1.2, size) for i, text in enumerate(sentences)]


def _escape(text: str) -> bytes:
    return text.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)").encode("latin-1")


def _rc4(key: bytes, data: bytes) -> bytes:
    state = list(range(256))
    j = 0
    for i in range(256):
        j = (j + state[i] + key[i % len(key)]) % 256
        state[i], state[j] = state[j], state[i]
    out = bytearray()
    i = j = 0
    for byte in data:
        i = (i + 1) % 256
        j = (j + state[i]) % 256
        state[i], state[j] = state[j], state[i]
        out.append(byte ^ state[(state[i] + state[j]) % 256])
    return bytes(out)


def _padded(password: str) -> bytes:
    return (password.encode("latin-1") + _PAD)[:32]


def build(
    pages: Sequence[Sequence[Line] | None],
    *,
    password: str | None = None,
    owner: str = "owner-password",
) -> bytes:
    """A PDF with these pages. A page of None is a picture with no text, like a scan.

    `password` (which may be empty, for a file locked only against changes) encrypts it.
    """
    document_id = hashlib.md5(repr(pages).encode()).digest()
    key = b""
    encryption = b""
    if password is not None:
        owner_value = _rc4(hashlib.md5(_padded(owner)).digest()[:5], _padded(password))
        permissions = -4
        key = hashlib.md5(
            _padded(password)
            + owner_value
            + permissions.to_bytes(4, "little", signed=True)
            + document_id
        ).digest()[:5]
        encryption = b"<< /Filter /Standard /V 1 /R 2 /P -4 /O <%s> /U <%s> >>" % (
            owner_value.hex().encode(),
            _rc4(key, _PAD).hex().encode(),
        )

    objects: dict[int, bytes] = {}
    next_number = 4  # 1 catalog, 2 page tree, 3 font

    def stream(number: int, extra: bytes, data: bytes) -> bytes:
        if key:
            seed = key + number.to_bytes(3, "little") + b"\x00\x00"
            data = _rc4(hashlib.md5(seed).digest()[:10], data)
        return b"<< %s /Length %d >>\nstream\n%s\nendstream" % (extra, len(data), data)

    kids: list[int] = []
    for page in pages:
        page_number, content_number = next_number, next_number + 1
        next_number += 2
        resources = b"/Font << /F1 3 0 R >>"
        if page is None:
            image_number = next_number
            next_number += 1
            objects[image_number] = stream(
                image_number,
                b"/Type /XObject /Subtype /Image /Width 4 /Height 4 /ColorSpace /DeviceGray "
                b"/BitsPerComponent 8",
                bytes(range(0, 256, 16)),
            )
            resources = b"/XObject << /Im %d 0 R >>" % image_number
            content = b"q %d 0 0 %d 0 0 cm /Im Do Q" % (WIDTH, HEIGHT)
        else:
            content = b"\n".join(
                b"BT /F1 %g Tf %g %g Td (%s) Tj ET"
                % (line.size, line.x, line.y, _escape(line.text))
                for line in page
            )
        objects[content_number] = stream(content_number, b"", content)
        objects[page_number] = (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] /Resources << %s >> "
            b"/Contents %d 0 R >>" % (WIDTH, HEIGHT, resources, content_number)
        )
        kids.append(page_number)

    objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[2] = b"<< /Type /Pages /Count %d /Kids [%s] >>" % (
        len(kids),
        b" ".join(b"%d 0 R" % k for k in kids),
    )
    objects[3] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"
    if encryption:
        objects[next_number] = encryption

    out = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = []
    for number in sorted(objects):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, objects[number])
    table = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(offsets) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    trailer = b"/Size %d /Root 1 0 R /ID [<%s> <%s>]" % (
        len(offsets) + 1,
        document_id.hex().encode(),
        document_id.hex().encode(),
    )
    if encryption:
        trailer += b" /Encrypt %d 0 R" % next_number
    out += b"trailer\n<< %s >>\nstartxref\n%d\n%%%%EOF\n" % (trailer, table)
    return bytes(out)


def _body(page: int) -> list[str]:
    return [
        f"Sentence {i} on page {page} describes how retrieval augmented generation is evaluated."
        for i in range(1, 13)
    ]


def normal_pages(count: int = 3) -> list[list[Line]]:
    """A small paper: title, headings, paragraphs, a caption, page numbers, references."""
    pages: list[list[Line]] = []
    for number in range(1, count + 1):
        lines = [Line("A Test Journal of Retrieval", 770, 8), Line(str(number), 30, 9, 300)]
        if number == 1:
            lines += [
                Line("A Small Study of Retrieval Evaluation", 720, 17),
                Line("Abstract", 690, 12),
            ]
            lines += paragraph(672, _body(number)[:6])
            lines += [Line("1 Introduction", 560, 12)]
            lines += paragraph(542, _body(number)[6:])
        elif number == count:
            lines += [Line("References", 720, 12)]
            lines += paragraph(702, ["Doe, J. 2024. A made-up reference used only in tests."])
        else:
            lines += [Line(f"{number} Method", 720, 12)]
            lines += paragraph(702, _body(number))
            lines += [Line("Figure 1: A caption under a figure that is not really there.", 400, 9)]
        pages.append(lines)
    return pages


def normal(count: int = 3) -> bytes:
    return build(normal_pages(count))


def scanned(count: int = 3) -> bytes:
    return build([None] * count)


def too_long() -> bytes:
    return normal(61)


def encrypted(password: str = "secret") -> bytes:
    return build(normal_pages(), password=password)


KINDS = {"normal": normal, "scanned": scanned, "long": too_long, "encrypted": encrypted}

if __name__ == "__main__":
    kind, target = sys.argv[1], Path(sys.argv[2])
    target.write_bytes(KINDS[kind]())
