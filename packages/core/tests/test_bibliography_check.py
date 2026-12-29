"""Telling a bibliography from prose, by what it is made of (slice 3.1)."""

from __future__ import annotations

import pytest

from litlens_core.references import MIN_WORDS, looks_like_references

SCIENCE_STYLE = (
    "69-72 (2016). J de Wit, et al., Atmospheric reconnaissance of the habitable-zone "
    "Earth-sized planets orbiting TRAPPIST-1. Nat. Astron. 1, 1-7 (2017). LJ Garcia, et al., "
    "HST/WFC3 transmission spectroscopy of the cold rocky planet. Astron. Astrophys. 665, A1 "
    "(2022). R Hu, F Gaillard, ES Kite, Narrow Loophole for H2-Dominated Atmospheres. ApJ 886, "
    "142 (2019). KJ Zahnle, DC Catling, The Cosmic Shoreline. Astrophys. J. 843, 122 (2017)."
)
ML_STYLE = (
    "Brown, T. et al. 2020. Language models are few-shot learners. In Advances in Neural "
    "Information Processing Systems, pages 1877-1901. Lewis, P. et al. 2020. Retrieval-augmented "
    "generation for knowledge-intensive NLP tasks. arXiv preprint arXiv:2005.11401. Khattab, O. "
    "and Zaharia, M. 2020. ColBERT. In Proceedings of the 43rd International ACM SIGIR."
)
AUTHOR_YEAR_PLAIN = (
    "Freedman, R.S., Lustig-Yaeger, J., Fortney, J.J., Lupu, R.E., Marley, M.S., Lodders, K.: "
    "Gaseous mean opacities for giant planet and ultracool dwarf atmospheres. ApJS 214(2), 25 "
    "(2014) arXiv:1409.4522 [astro-ph.EP]. https://doi.org/10.1088/0067-0049/214/2/25 Harris, "
    "C.R., Millman, K.J.: Array programming with NumPy. Nature 585, 357-362 (2020). Hunter, "
    "J.D.: Matplotlib: A 2d graphics environment. Computing in Science Engineering 9(3), 90-95 "
    "(2007) https://doi.org/10.1109/MCSE.2007.55 Husser, T.O., et al.: A new extensive library "
    "of PHOENIX stellar atmospheres. A&A 553, A6 (2013) arXiv:1303.5632."
)
PROSE_WITH_CITATIONS = (
    "Recent works on dense retrievers typically adopt a dual-encoder architecture (Yih et al., "
    "2011; Reimers and Gurevych, 2019; Karpukhin et al., 2020; Ni et al., 2022). With "
    "dual-encoders, each query and document is encoded into a low-dimensional feature vector "
    "respectively, and their relevance is measured by a non-parametric similarity function "
    "between embedding vectors (Mussmann and Ermon, 2016), as shown by Lewis et al. (2020) and "
    "Izacard and Grave (2021) in their studies of open-domain question answering."
)
AUTHOR_LIST = (
    "Z. Rustamkulov 1* , D. K. Sing 1,2 , S. Mukherjee 3 , E. M. May 4 , J. Kirk 5,6,7 , E. "
    "Schlawin 8 , M. R. Line 9 , C. Piaulet 10 , A. L. Carter 11 , J. K. Barstow 43 , T. J. Bell "
    "46 , J. Blecic 47,48 , J. Brande 49 , S. Casewell 50 , Q. Changeat 51,19,52 , K. Colon 21"
)
TABLE = (
    "Surface pressure (bar) | Composition | Heat redistribution factor\n"
    "1 | N2 + 100 ppm CO2 | 0.5\n10 | CO2 | 0.5\n" + "90 | CO2 | 1.0\n" * 14
)
HALF_AND_HALF = (
    "We discuss what these results mean for the detection of atmospheres on rocky planets "
    "and why the observations were designed in the way that they were, since the signal is "
    "small and the star is active and the planet is close to it in the sky. "
    "References. J de Wit, et al., Atmospheric reconnaissance of TRAPPIST-1. Nat. Astron. 1, "
    "1-7 (2017). R Hu, F Gaillard, Narrow Loophole. ApJ 886, 142 (2019)."
)


@pytest.mark.parametrize(
    "text", [SCIENCE_STYLE, ML_STYLE, AUTHOR_YEAR_PLAIN], ids=["science", "ml", "plain"]
)
def test_passages_made_of_entries_are_bibliography(text: str) -> None:
    assert looks_like_references(text)


@pytest.mark.parametrize(
    "text",
    [PROSE_WITH_CITATIONS, AUTHOR_LIST, TABLE, HALF_AND_HALF, ""],
    ids=["prose with citations", "author list", "table", "half and half", "empty"],
)
def test_prose_author_lists_tables_and_mixed_passages_are_not(text: str) -> None:
    assert not looks_like_references(text)


def test_a_passage_shorter_than_the_minimum_is_never_judged() -> None:
    short = " ".join(SCIENCE_STYLE.split()[: MIN_WORDS - 1])
    assert not looks_like_references(short)
    assert looks_like_references(" ".join(SCIENCE_STYLE.split()[: MIN_WORDS + 10]))


def test_prose_that_names_a_journal_and_a_year_is_still_prose() -> None:
    text = (
        "The result was published in Nature in 2023 and discussed widely, and we think that it "
        "is the most important of the results that have been reported for this kind of planet "
        "in the last few years, in part because the data are of such high quality and the "
        "analysis was done with such care by a team that has a great deal of experience."
    )
    assert not looks_like_references(text)


def test_a_bibliography_with_a_few_everyday_words_is_still_found() -> None:
    assert looks_like_references("See also the work of " + SCIENCE_STYLE)
