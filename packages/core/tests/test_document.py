from litlens_core.document import Metadata, clean


def test_clean_makes_text_storable() -> None:
    assert clean("a\x00b \n\t c\x1f\ud800d  ") == "a b c d"
    assert clean("café — naïve") == "café — naïve"


def test_metadata_is_empty_until_found() -> None:
    empty = Metadata()
    assert (empty.title, empty.authors, empty.year, empty.journal, empty.doi) == (
        None,
        (),
        None,
        None,
        None,
    )
