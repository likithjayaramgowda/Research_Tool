"""The upload checks, at and just past every limit."""

import pytest

from litlens_core.limits import MAX_FILE_BYTES, MAX_PAPERS, MAX_STUDENT_BYTES
from litlens_core.uploads import PDF_TYPE, check_file, check_library


@pytest.mark.parametrize("name", ["a.pdf", "A.PDF", "x" * 251 + ".pdf", "été 論文.pdf"])
def test_an_ordinary_pdf_is_accepted(name: str) -> None:
    assert check_file(name, 1, PDF_TYPE) is None


def test_the_per_file_limit_is_inclusive() -> None:
    assert check_file("a.pdf", MAX_FILE_BYTES, PDF_TYPE) is None
    assert check_file("a.pdf", MAX_FILE_BYTES + 1, PDF_TYPE) == "file_too_large"


@pytest.mark.parametrize(
    ("name", "size", "content_type", "problem"),
    [
        ("", 1, PDF_TYPE, "invalid_file_name"),
        ("   ", 1, PDF_TYPE, "invalid_file_name"),
        ("x" * 252 + ".pdf", 1, PDF_TYPE, "invalid_file_name"),
        ("a\x00.pdf", 1, PDF_TYPE, "invalid_file_name"),
        ("a.txt", 1, "text/plain", "not_a_pdf"),
        ("a.pdf", 1, "text/plain", "not_a_pdf"),
        ("a.exe", 1, PDF_TYPE, "not_a_pdf"),
        ("a.pdf", 1, "", "not_a_pdf"),
        ("a.pdf", 0, PDF_TYPE, "file_empty"),
        ("a.pdf", -5, PDF_TYPE, "file_empty"),
    ],
)
def test_bad_files_are_named(name: str, size: int, content_type: str, problem: str) -> None:
    assert check_file(name, size, content_type) == problem


def test_the_paper_count_limit() -> None:
    assert check_library([1] * (MAX_PAPERS - 1), 1) is None
    assert check_library([1] * MAX_PAPERS, 1) == "paper_limit_reached"


def test_the_total_size_limit_is_inclusive_and_counts_the_new_file() -> None:
    assert check_library([MAX_STUDENT_BYTES - 10], 10) is None
    assert check_library([MAX_STUDENT_BYTES - 10], 11) == "storage_limit_reached"
    assert check_library([], MAX_STUDENT_BYTES + 1) == "storage_limit_reached"
