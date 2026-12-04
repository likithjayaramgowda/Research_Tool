import pytest

import pdfs
from litlens_core.limits import MAX_PAGES
from litlens_worker.errors import RefusedError
from litlens_worker.preflight import check_pdf, open_pdf


def reason(data: bytes) -> str:
    with pytest.raises(RefusedError) as refusal:
        check_pdf(data)
    return refusal.value.reason


def test_a_normal_paper_passes() -> None:
    assert check_pdf(pdfs.normal(3)) == 3


def test_sixty_pages_are_allowed_and_sixty_one_are_not() -> None:
    assert check_pdf(pdfs.normal(MAX_PAGES)) == 60
    assert reason(pdfs.too_long()) == "too_many_pages"


def test_a_scan_has_no_text_layer() -> None:
    assert reason(pdfs.scanned()) == "no_text_layer"


@pytest.mark.parametrize(("blank", "passes"), [(2, True), (3, False)])
def test_half_the_pages_need_text(blank: int, passes: bool) -> None:
    data = pdfs.build([*pdfs.normal_pages(2), *([None] * blank)])
    if passes:
        assert check_pdf(data) == 4
    else:
        assert reason(data) == "no_text_layer"


def test_a_password_is_refused_but_a_copy_lock_is_not() -> None:
    assert reason(pdfs.encrypted("secret")) == "encrypted_pdf"
    assert check_pdf(pdfs.encrypted("")) == 3


@pytest.mark.parametrize("data", [b"", b"hello", b"%PDF-1.4 then nonsense"])
def test_rubbish_is_corrupt(data: bytes) -> None:
    assert reason(data) == "corrupt_pdf"


def test_open_pdf_gives_the_document() -> None:
    document = open_pdf(pdfs.normal(2))
    assert len(document) == 2
    document.close()
