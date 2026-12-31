"""POST /api/v1/papers/{id}/card with a pretend Supabase and a scripted model (slice 3.1, D43).

The order is checked by what the fakes SEE: the scripted model refuses to run unless a card has
already been charged, and the embedder fails the test if anything asks it for a vector (a card
uses stored vectors).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fake_llm import FakeClock, FakeProvider
from fake_supabase import FakeSupabase
from fastapi.testclient import TestClient
from test_questions import AUTH, C1, C2, C3, MODEL, P1, TEXT1, TEXT2, TEXT3, chunk_row, hit

from app import cards, questions
from app.main import app
from app.supabase import Reply
from litlens_core.answer import AnswerSettings
from litlens_core.cards import FIELDS
from litlens_core.cards.phrases import PHRASES
from litlens_core.cards.schema import Field
from litlens_core.llm import LLMClient, ProviderRejectedError, RateLimitedError, Request, Usage
from litlens_core.llm.types import Completion

client = TestClient(app)
CA = "cccccccc-0000-0000-0000-0000000000aa"
C4 = "cccccccc-0000-0000-0000-0000000000c4"
CR = "cccccccc-0000-0000-0000-0000000000cc"
COLLECTION = "22222222-2222-2222-2222-222222222222"
TITLE = "Sleep Regularity and Attention"
#: The paper's abstract: prose, so it is chosen as the lead passage (TEXT1 is its first sentence).
ABSTRACT = (
    f"{TEXT1} We followed two hundred shift workers for a month and compared their sleep logs "
    "with a computer task. The pattern held in every group we studied, and it was largest in "
    "the people who slept least on work nights."
)
AUTHORS = "Aisha Calloway University of Nowhere a.calloway@nowhere.edu Ben Ito Other University"
PROMPTS = "Prompt used for the grader: answer yes or no. Grader instructions follow."


def sentence(text: str, *sources: int) -> dict[str, Any]:
    return {"text": text, "sources": list(sources)}


def model_card(**fields: Any) -> str:
    """What the model says: every field null unless given."""
    return json.dumps({name: fields.get(name) for name in FIELDS})


GOOD = model_card(
    question=[sentence("Does irregular sleep hurt attention?", 1)],
    findings=[
        sentence("Bedtimes that varied went with 31% more attention errors.", 1),
        sentence("Timed light reduced drift.", 2),
    ],
)


class NoEmbedder:
    def embed(self, token: str, text: str) -> list[float]:
        raise AssertionError("a card must not ask for an embedding")


class CheckedProvider(FakeProvider):
    """Fails the test if the model is called before a card was charged."""

    database: FakeSupabase | None = None

    def complete(self, request: Request) -> Completion:
        assert self.database is not None
        kinds = [c.body["kind"] for c in self.database.made("POST", "/rest/v1/rpc/record_usage")]
        assert "paper_card" in kinds, "the model was called before the card was charged"
        return super().complete(request)


CHECK_MODEL = "qwen/qwen3.8-27b"
RECORDED = json.loads(
    (Path(__file__).parents[2] / "packages/core/tests/data/qwen_support_ragbench.json").read_text()
)


class FreedAfter(FakeProvider):
    """The second reader. Fails the test if it runs after the one-in-flight slot was given back
    or before the card was charged: it must run inside both."""

    database: FakeSupabase | None = None

    def complete(self, request: Request) -> Completion:
        assert self.database is not None
        assert request.model == CHECK_MODEL, "the check must run on its own model"
        assert "paper_card" in kinds(self.database), "the check ran before the card was charged"
        assert not freed(self.database, 1), "the check ran after the slot was given back"
        return super().complete(request)


class Rig:
    def __init__(self, supabase: FakeSupabase, monkeypatch: pytest.MonkeyPatch) -> None:
        self.supabase = supabase
        self.provider = CheckedProvider({MODEL: [GOOD]}, usage=Usage(4300, 310))
        self.provider.database = supabase
        self.steps: list[str] = []
        self.unconfigured = False
        #: The second reader. None until a test turns it on with `check_with`.
        self.checker: FreedAfter | None = None
        supabase.papers = [
            {
                "id": P1,
                "title": "Sleep Regularity and Attention",
                "status": "ready",
                "collection_id": COLLECTION,
            }
        ]
        supabase.chunk_rows = [
            {**chunk_row(CA, P1, AUTHORS, 1, TITLE), "ordinal": 0, "section": None},
            {**chunk_row(C1, P1, ABSTRACT, 1, TITLE), "ordinal": 1, "section": "Abstract"},
            {**chunk_row(C2, P1, TEXT2, 5, TITLE), "ordinal": 2},
            {**chunk_row(C3, P1, TEXT3, 2, TITLE), "ordinal": 3},
        ]
        supabase.search = Reply(200, [hit(C2, P1, 0.9, 1), hit(C1, P1, 0.8, 2)])
        monkeypatch.setattr(cards, "services", self.services)

    def services(self) -> questions.Services:
        clock = FakeClock()

        def llm() -> LLMClient:
            if self.unconfigured:
                raise RuntimeError("no key")
            return LLMClient(self.provider, [MODEL], sleep=clock.sleep, clock=clock)

        def second() -> LLMClient:
            assert self.checker is not None
            return LLMClient(self.checker, [CHECK_MODEL], sleep=clock.sleep, clock=clock)

        return questions.Services(
            embedder=NoEmbedder(),
            client=llm,
            settings=AnswerSettings(min_similarity=0.8),
            checker=second if self.checker is not None else None,
            step=self.steps.append,
        )

    def make(self, paper: str = P1) -> Any:
        return client.post(f"/api/v1/papers/{paper}/card", headers=AUTH)

    def says(self, text: str) -> None:
        self.provider.script[MODEL] = [text]

    def check_with(self, *steps: Any, usage: Usage | None = None) -> FreedAfter:
        """Turn the second reader on; it answers with these steps (JSON text, or an error)."""
        self.checker = FreedAfter({CHECK_MODEL: list(steps)}, usage=usage or Usage(2700, 240))
        self.checker.database = self.supabase
        return self.checker


@pytest.fixture
def rig(supabase: FakeSupabase, monkeypatch: pytest.MonkeyPatch) -> Rig:
    return Rig(supabase, monkeypatch)


def saved(supabase: FakeSupabase) -> list[dict[str, Any]]:
    return [c.body for c in supabase.made("POST", "/rest/v1/paper_cards")]


def kinds(supabase: FakeSupabase) -> list[str]:
    return [c.body["kind"] for c in supabase.made("POST", "/rest/v1/rpc/record_usage")]


def freed(supabase: FakeSupabase, times: int = 1) -> bool:
    return len(supabase.made("POST", "/rest/v1/rpc/end_question")) == times


# ── a card is made ──────────────────────────────────────────────────────────────────────────
def test_a_card_is_made_checked_and_saved_with_the_students_own_token(rig: Rig) -> None:
    response = rig.make()
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "made" and body["paper_id"] == P1 and body["removed"] == 0
    assert [s["text"] for s in body["fields"]["findings"]] == [
        "Bedtimes that varied went with 31% more attention errors.",
        "Timed light reduced drift.",
    ]
    assert body["fields"]["findings"][1]["citations"] == [C2]  # source 2 is the second passage
    assert body["fields"]["method"] == []
    assert {s["chunk_id"] for s in body["sources"]} == {C1, C2}
    (row,) = saved(rig.supabase)
    assert row["paper_id"] == P1 and row["prompt_version"] == "card@3" and row["model"] == MODEL
    assert row["question"] == "Does irregular sleep hurt attention?"
    assert row["method"] is None
    assert row["citations"]["findings"][0] == {
        "text": "Bedtimes that varied went with 31% more attention errors.",
        "chunks": [C1],
    }
    assert "created_at" in row


def test_the_card_is_charged_once_before_the_model_and_tokens_are_tallied(rig: Rig) -> None:
    rig.make()
    assert kinds(rig.supabase)[0] == "paper_card"
    assert kinds(rig.supabase).count("paper_card") == 1
    assert kinds(rig.supabase)[1:] == ["input_tokens", "output_tokens"]
    assert freed(rig.supabase)


def test_the_remaining_cards_come_back(rig: Rig) -> None:
    rig.supabase.usage = Reply(200, 7)
    assert rig.make().json()["remaining"] == 7


def test_five_searches_limited_to_this_paper_with_the_fixed_phrases_and_no_embedding(
    rig: Rig,
) -> None:
    rig.make()  # NoEmbedder would have failed it
    searches = [c.body for c in rig.supabase.made("POST", "/rest/v1/rpc/hybrid_search")]
    assert [s["query_text"] for s in searches] == [PHRASES[name] for name in FIELDS]
    assert all(s["only_papers"] == [P1] and s["collection"] == COLLECTION for s in searches)
    assert [s["match_count"] for s in searches] == [cards.CANDIDATES_PER_FIELD] * 4 + [3]
    assert all(len(s["query_embedding"]) > 100 for s in searches)


def test_the_lead_passage_comes_first_and_nothing_is_sent_twice(rig: Rig) -> None:
    rig.make()
    (request,) = rig.provider.seen
    text = request.messages[1].content
    assert text.index("[1] ") < text.index(TEXT1) < text.index("[2] ") < text.index(TEXT2)
    assert text.count(TEXT1) == 1 and text.count(TEXT2) == 1
    assert TEXT3 not in text  # never found by a search and not first
    assert request.max_tokens == cards.CARD_MAX_OUTPUT_TOKENS and request.json_schema is not None


# ── the checks ──────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("claim", "why"),
    [
        (sentence("It was found without any citation."), "uncited"),
        (sentence("It cites a passage that was never sent.", 9), "wrong source number"),
        (sentence("It reports a 47% drop in errors.", 1), "a number not in the cited passage"),
        (sentence('It says "something nobody wrote".', 1), "a quote not in the passage"),
    ],
)
def test_a_sentence_that_fails_a_check_is_removed_and_the_rest_stay(
    claim: dict[str, Any], why: str, rig: Rig
) -> None:
    rig.says(model_card(findings=[claim, sentence("Timed light reduced drift.", 2)]))
    body = rig.make().json()
    assert body["status"] == "made" and body["removed"] == 1, why
    assert [s["text"] for s in body["fields"]["findings"]] == ["Timed light reduced drift."]


def test_a_number_is_checked_against_the_passage_it_cites_not_another(rig: Rig) -> None:
    rig.says(model_card(findings=[sentence("Errors rose by 31% in the first study.", 2)]))
    body = rig.make().json()  # 31% is in passage 1, but the sentence cites passage 2
    assert body["status"] == "empty" and saved(rig.supabase) == []


def test_a_field_with_nothing_left_is_empty_but_the_card_is_kept(rig: Rig) -> None:
    rig.says(
        model_card(
            method=[sentence("Uncited.")],
            findings=[sentence("Timed light reduced drift.", 2)],
        )
    )
    body = rig.make().json()
    assert body["status"] == "made" and body["fields"]["method"] == []
    (row,) = saved(rig.supabase)
    assert row["method"] is None and "method" not in row["citations"]
    # The model wrote something for method and a check took it out: "left out", not "not found".
    assert body["left_out"] == ["method"] and row["left_out"] == ["method"]


def test_a_field_the_model_left_empty_is_not_left_out(rig: Rig) -> None:
    rig.says(model_card(findings=[sentence("Timed light reduced drift.", 2)]))
    body = rig.make().json()
    (row,) = saved(rig.supabase)
    assert body["left_out"] == [] and row["left_out"] == []


def test_when_every_field_is_empty_nothing_is_saved_and_it_says_so(rig: Rig) -> None:
    rig.says(model_card())
    body = rig.make().json()
    assert body["status"] == "empty" and body["message"] == cards.EMPTY_MESSAGE
    assert saved(rig.supabase) == []
    assert kinds(rig.supabase)[0] == "paper_card"  # it was still charged
    assert all(body["fields"][name] == [] for name in FIELDS)
    assert freed(rig.supabase)


def test_a_paper_with_no_passages_costs_a_card_and_saves_nothing(rig: Rig) -> None:
    rig.supabase.chunk_rows = []
    rig.supabase.search = Reply(200, [])
    body = rig.make().json()
    assert body["status"] == "empty" and rig.provider.seen == [] and saved(rig.supabase) == []
    assert freed(rig.supabase)


def test_a_failed_save_is_an_error_and_the_old_card_is_untouched(rig: Rig) -> None:
    rig.supabase.card_saved = Reply(403, {"code": "42501"})
    response = rig.make()
    assert response.status_code == 502
    assert response.json()["detail"]["code"] == "supabase_unavailable"


# ── refusals ────────────────────────────────────────────────────────────────────────────────
def test_a_paper_that_is_not_the_students_is_refused_before_any_charge(rig: Rig) -> None:
    rig.supabase.papers = []
    response = rig.make()
    assert (response.status_code, response.json()["detail"]["code"]) == (404, "paper_not_found")
    assert kinds(rig.supabase) == [] and rig.provider.seen == []


def test_a_paper_that_is_not_ready_is_refused_before_any_charge(rig: Rig) -> None:
    rig.supabase.papers[0]["status"] = "reading"
    response = rig.make()
    assert (response.status_code, response.json()["detail"]["code"]) == (409, "paper_not_ready")
    assert kinds(rig.supabase) == []


def test_a_bad_id_is_refused_before_any_charge(rig: Rig) -> None:
    assert rig.make("not-an-id").status_code == 404
    assert kinds(rig.supabase) == []


def test_a_demo_session_is_refused_before_any_charge(rig: Rig) -> None:
    rig.supabase.user = Reply(200, {"id": "u", "is_anonymous": True})
    response = rig.make()
    assert response.status_code == 403
    assert kinds(rig.supabase) == [] and rig.provider.seen == []


def test_no_key_is_refused_before_any_charge(rig: Rig) -> None:
    rig.unconfigured = True
    response = rig.make()
    assert (response.status_code, response.json()["detail"]["code"]) == (503, "ai_not_configured")
    assert kinds(rig.supabase) == []


def test_a_question_in_flight_blocks_a_card_and_charges_nothing(rig: Rig) -> None:
    rig.supabase.slot = Reply(200, None)
    response = rig.make()
    assert (response.status_code, response.json()["detail"]["code"]) == (429, "question_in_flight")
    assert kinds(rig.supabase) == []


@pytest.mark.parametrize("code", ["allowance_spent", "ceiling_reached"])
def test_a_spent_allowance_refuses_before_the_model_and_frees_the_slot(code: str, rig: Rig) -> None:
    rig.supabase.usage = Reply(429, {"code": code, "message": code})
    response = rig.make()
    assert (response.status_code, response.json()["detail"]["code"]) == (429, code)
    assert rig.provider.seen == [] and saved(rig.supabase) == []
    assert freed(rig.supabase)


def test_a_busy_model_says_so_keeps_the_charge_and_frees_the_slot(rig: Rig) -> None:
    rig.provider.script[MODEL] = [RateLimitedError(45)]
    response = rig.make()
    assert (response.status_code, response.json()["detail"]["code"]) == (429, "provider_busy")
    assert kinds(rig.supabase).count("paper_card") == 1  # charged, never refunded
    assert saved(rig.supabase) == []
    assert freed(rig.supabase)


def test_a_model_that_cannot_match_the_schema_is_an_outage_not_a_card(rig: Rig) -> None:
    rig.says("this is not json")
    response = rig.make()
    assert (response.status_code, response.json()["detail"]["code"]) == (
        503,
        "provider_unavailable",
    )
    assert saved(rig.supabase) == [] and freed(rig.supabase)


def test_a_rejected_request_is_an_outage_too(rig: Rig) -> None:
    rig.provider.script[MODEL] = [ProviderRejectedError(400, "context_length_exceeded")]
    assert rig.make().status_code == 503
    assert freed(rig.supabase)


def test_the_source_cap_keeps_the_best_ranked_passages(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cards, "CARD_SOURCE_CHARS", len(ABSTRACT) + 5)
    rig.make()
    (request,) = rig.provider.seen
    assert ABSTRACT in request.messages[1].content and TEXT2 not in request.messages[1].content


def appendix_rows() -> list[dict[str, Any]]:
    """A References heading, then an appendix under "A.1 Prompts" (a letter counts as an appendix
    only after References or an Appendix heading)."""
    references = {
        **chunk_row(CR, P1, "Doe, J. 2020.", 9, TITLE),
        "ordinal": 8,
        "section": "References",
        "is_reference": True,
    }
    prompts = {**chunk_row(C4, P1, PROMPTS, 20, TITLE), "ordinal": 9, "section": "A.1 Prompts"}
    return [references, prompts]


# ── which passages are sent (slice 3.1, card@2) ─────────────────────────────────────────────
def sent(rig: Rig) -> str:
    (request,) = rig.provider.seen
    return request.messages[1].content


def test_the_abstract_leads_and_the_author_list_is_never_sent(rig: Rig) -> None:
    rig.make()
    text = sent(rig)
    assert text.index("[1] ") < text.index(ABSTRACT) < text.index("[2] ")
    assert AUTHORS not in text


def test_without_an_abstract_the_first_prose_passage_leads(rig: Rig) -> None:
    rig.supabase.chunk_rows[1]["section"] = "1 Introduction"
    rig.supabase.search = Reply(200, [])
    rig.make()
    text = sent(rig)
    assert ABSTRACT in text and AUTHORS not in text and text.index("[1] ") < text.index(ABSTRACT)


def test_a_paper_with_no_prose_start_sends_only_what_the_searches_found(rig: Rig) -> None:
    rig.supabase.chunk_rows[1]["text"] = AUTHORS + " 1 2 3"
    rig.make()
    text = sent(rig)
    assert "[1] " in text and TEXT2 in text and ABSTRACT not in text


def test_the_method_prefers_passages_outside_appendices_by_heading(rig: Rig) -> None:
    rig.supabase.chunk_rows += appendix_rows()
    rig.supabase.search_for[PHRASES["method"]] = Reply(
        200, [hit(C4, P1, 0.9, 1), hit(C2, P1, 0.8, 2)]
    )
    rig.make()
    assert PROMPTS not in sent(rig) and TEXT2 in sent(rig)


def test_the_method_uses_an_appendix_only_when_nothing_else_was_found(rig: Rig) -> None:
    rig.supabase.chunk_rows += appendix_rows()
    rig.supabase.search_for[PHRASES["method"]] = Reply(200, [hit(C4, P1, 0.9, 1)])
    rig.make()
    assert PROMPTS in sent(rig)


@pytest.mark.parametrize("name", ["question", "data", "findings"])
def test_question_data_and_findings_also_prefer_passages_outside_appendices(
    name: Field, rig: Rig
) -> None:
    rig.supabase.chunk_rows += appendix_rows()
    rig.supabase.search_for[PHRASES[name]] = Reply(200, [hit(C4, P1, 0.9, 1), hit(C3, P1, 0.8, 2)])
    rig.make()
    assert PROMPTS not in sent(rig) and TEXT3 in sent(rig)


def test_the_limitations_do_not_leave_appendices_out_because_a_limitations_section_may_be_one(
    rig: Rig,
) -> None:
    rig.supabase.chunk_rows += appendix_rows()
    rig.supabase.search_for[PHRASES["limitations"]] = Reply(
        200, [hit(C4, P1, 0.9, 1), hit(C3, P1, 0.8, 2)]
    )
    rig.make()
    assert PROMPTS in sent(rig) and TEXT3 in sent(rig)


def test_methods_printed_after_the_references_still_count_as_the_main_text(rig: Rig) -> None:
    late = {**chunk_row(C4, P1, PROMPTS, 20, TITLE), "ordinal": 9, "section": "Methods"}
    rig.supabase.chunk_rows += [late]
    rig.supabase.search_for[PHRASES["method"]] = Reply(200, [hit(C4, P1, 0.9, 1)])
    rig.make()
    assert PROMPTS in sent(rig)


def test_a_limitation_without_an_exact_quote_is_dropped_and_one_with_it_is_kept(rig: Rig) -> None:
    rig.says(
        model_card(
            limitations=[
                sentence("The authors say the sample is small.", 2),
                sentence('The drift gain is stated only for "a third in rotating workers".', 2),
            ]
        )
    )
    body = rig.make().json()
    assert body["removed"] == 1
    assert [s["text"] for s in body["fields"]["limitations"]] == [
        'The drift gain is stated only for "a third in rotating workers".'
    ]


def test_a_section_called_limitations_is_sent_for_the_limitations_even_if_no_search_found_it(
    rig: Rig,
) -> None:
    text = "Our sample came from a single hospital, so the results may not carry over elsewhere."
    section = {**chunk_row(C4, P1, text, 9, TITLE), "ordinal": 9, "section": "7 Limitations"}
    rig.supabase.chunk_rows += [section]
    rig.make()
    assert text in sent(rig)


def test_the_limitations_passage_goes_before_what_the_search_found(rig: Rig) -> None:
    text = "Our sample came from a single hospital, so the results may not carry over elsewhere."
    section = {**chunk_row(C4, P1, text, 9, TITLE), "ordinal": 9, "section": "Limitations"}
    rig.supabase.chunk_rows += [section]
    rig.supabase.search_for[PHRASES["limitations"]] = Reply(200, [hit(C3, P1, 0.9, 1)])
    rig.make()
    assert sent(rig).index(text) < sent(rig).index(TEXT3)


BIBLIOGRAPHY = (
    "69-72 (2016). J de Wit, et al., Atmospheric reconnaissance of the habitable-zone planets "
    "orbiting TRAPPIST-1. Nat. Astron. 1, 1-7 (2017). LJ Garcia, et al., HST/WFC3 transmission "
    "spectroscopy of the cold rocky planet. Astron. Astrophys. 665, A1 (2022). R Hu, F Gaillard, "
    "Narrow Loophole for atmospheres. ApJ 886, 142 (2019). KJ Zahnle, The Cosmic Shoreline. "
    "Astrophys. J. 843, 122 (2017)."
)


def test_a_bibliography_under_any_heading_is_never_sent(rig: Rig) -> None:
    listing = {**chunk_row(C4, P1, BIBLIOGRAPHY, 9, TITLE), "ordinal": 5, "section": "Discussion"}
    rig.supabase.chunk_rows += [listing]
    rig.supabase.search_for[PHRASES["data"]] = Reply(
        200, [hit(C4, P1, 0.9, 1), hit(C3, P1, 0.8, 2)]
    )
    rig.make()
    assert BIBLIOGRAPHY not in sent(rig) and TEXT3 in sent(rig)


def test_a_bibliography_is_not_the_lead_even_if_it_is_the_first_prose_looking_passage(
    rig: Rig,
) -> None:
    rig.supabase.chunk_rows[1]["section"] = "1 Introduction"
    rig.supabase.chunk_rows[1]["text"] = BIBLIOGRAPHY
    rig.make()
    assert BIBLIOGRAPHY not in sent(rig) and TEXT2 in sent(rig)


def test_normal_prose_with_citations_is_still_sent(rig: Rig) -> None:
    cited = (
        "Recent work on dense retrievers adopts a dual-encoder design (Yih et al., 2011; Lewis "
        "et al., 2020; Karpukhin et al., 2020), as shown in studies of open-domain question "
        "answering by Izacard and Grave (2021), and it is the setting we study here."
    )
    prose = {**chunk_row(C4, P1, cited, 4, TITLE), "ordinal": 6, "section": "Related Work"}
    rig.supabase.chunk_rows += [prose]
    rig.supabase.search_for[PHRASES["data"]] = Reply(200, [hit(C4, P1, 0.9, 1)])
    rig.make()
    assert cited in sent(rig)


def test_a_bibliography_that_reads_like_prose_is_still_not_the_lead(rig: Rig) -> None:
    from litlens_core.cards import reads_as_prose
    from litlens_core.references import looks_like_references

    chatty_bibliography = (
        "Kirk et al. Atmospheric retrieval modeling for the sub-Earth in transits observed with "
        "the telescope. Astrophys. J. 843, 122 (2017). Hu and Gaillard. A narrow loophole in "
        "habitable atmospheres of rocky planets around cool stars. Nat. Astron. 1, 1-7 (2017). "
        "Garcia et al. Transmission spectroscopy of cold rocky planets with space telescopes. "
        "Astron. Astrophys. 665, A1 (2022). Zahnle and Catling. The cosmic shoreline: atmosphere "
        "retention across the solar system. ApJ 886, 142 (2019). Harris et al. Array programming "
        "with numbers for scientists. Nature 585, 357-362 (2020)."
    )
    assert reads_as_prose(chatty_bibliography) and looks_like_references(chatty_bibliography)
    rig.supabase.chunk_rows[1]["section"] = "1 Introduction"
    rig.supabase.chunk_rows[1]["text"] = chatty_bibliography
    rig.make()
    assert chatty_bibliography not in sent(rig)


# ── the second reader: a warning, never a removal (round 4) ─────────────────────────────────
#: A card shaped like the RAGBench draft whose real qwen reply is recorded in RECORDED: the same
#: sentence ids (question1, method1, method2, data1, findings1), the same two doubted.
RAGBENCH_SHAPED = model_card(
    question=[sentence("Does irregular sleep hurt attention?", 1)],
    method=[
        sentence("Two hundred shift workers were followed for a month.", 1),
        sentence("Sleep logs were compared with a computer task.", 1),
    ],
    data=[sentence("The data are sleep logs of shift workers.", 1)],
    findings=[sentence("Bedtimes that varied went with 31% more attention errors.", 1)],
)


def recorded_reply() -> str:
    return json.dumps({"verdicts": RECORDED["verdicts"]})


def test_a_doubted_sentence_stays_with_a_one_line_note_and_the_card_says_it_was_checked(
    rig: Rig,
) -> None:
    rig.says(RAGBENCH_SHAPED)
    rig.check_with(recorded_reply())
    body = rig.make().json()
    assert body["status"] == "made" and body["checked"] == "model" and body["flagged"] == 2
    method = body["fields"]["method"]
    assert [s["text"] for s in method] == [
        "Two hundred shift workers were followed for a month.",
        "Sleep logs were compared with a computer task.",
    ]  # both stay: it is a warning
    assert "note" in method[0] and "note" not in method[1]
    assert "note" in body["fields"]["data"][0]
    assert (
        "note" not in body["fields"]["question"][0] and "note" not in body["fields"]["findings"][0]
    )
    assert all(
        0 < len(s["note"]) <= 140
        for f in ("method", "data")
        for s in body["fields"][f]
        if "note" in s
    )
    (row,) = saved(rig.supabase)
    assert row["checked"] == "model"
    assert row["citations"]["method"][0]["note"] == method[0]["note"]
    assert "note" not in row["citations"]["method"][1]
    assert row["data"] == "The data are sleep logs of shift workers."  # the text is not changed


def test_the_second_reader_costs_no_second_charge_and_its_tokens_are_tallied_with_the_cards(
    rig: Rig,
) -> None:
    rig.says(RAGBENCH_SHAPED)
    checker = rig.check_with(recorded_reply(), usage=Usage(2700, 240))
    body = rig.make().json()
    assert kinds(rig.supabase).count("paper_card") == 1
    assert len(checker.seen) == 1  # one call for the whole card
    amounts = {
        c.body["kind"]: c.body["amount"]
        for c in rig.supabase.made("POST", "/rest/v1/rpc/record_usage")
        if c.body["kind"].endswith("_tokens")
    }
    assert amounts == {"input_tokens": 4300 + 2700, "output_tokens": 310 + 240}
    assert body["usage"] == {"input_tokens": 7000, "output_tokens": 550}
    assert freed(rig.supabase)  # the slot was given back once, after both readings


def test_the_second_reader_sees_each_sentence_with_only_the_passages_it_cites(rig: Rig) -> None:
    rig.says(
        model_card(
            question=[sentence("Does irregular sleep hurt attention?", 1)],
            findings=[sentence("Timed light reduced drift.", 2)],
        )
    )
    checker = rig.check_with(json.dumps({"verdicts": []}))
    rig.make()
    (request,) = checker.seen
    text = request.messages[-1].content
    assert "Sentence question1: Does irregular sleep hurt attention?" in text
    assert "Sentence findings1: Timed light reduced drift." in text
    first, second = text.split("Sentence findings1:")
    assert "[1]" in first and "[2]" not in first  # the question sentence cites passage 1 only
    assert "[2]" in second and TEXT2 in second


def test_a_busy_second_reader_still_saves_the_card_as_not_double_checked(rig: Rig) -> None:
    rig.check_with(RateLimitedError(45))
    body = rig.make().json()
    assert body["status"] == "made" and body["checked"] == "none" and body["flagged"] == 0
    (row,) = saved(rig.supabase)
    assert row["checked"] == "none" and row["findings"]
    assert kinds(rig.supabase).count("paper_card") == 1 and freed(rig.supabase)


def test_a_second_reader_out_of_quota_for_the_day_is_the_same(rig: Rig) -> None:
    rig.check_with(RateLimitedError(40_000))
    assert rig.make().json()["checked"] == "none"
    assert saved(rig.supabase)[0]["checked"] == "none"


@pytest.mark.parametrize(
    "failure",
    [ProviderRejectedError(400, "model_decommissioned"), "this is not json", RuntimeError("boom")],
)
def test_any_failure_of_the_second_reader_loses_nothing(failure: Any, rig: Rig) -> None:
    rig.check_with(failure)
    body = rig.make().json()
    assert body["status"] == "made" and body["checked"] == "none"
    assert saved(rig.supabase)[0]["checked"] == "none" and freed(rig.supabase)


def test_a_sentence_the_second_reader_skipped_keeps_its_place_and_the_card_is_not_whole(
    rig: Rig,
) -> None:
    rig.check_with(
        json.dumps({"verdicts": [{"id": "question1", "supported": False, "reason": "No."}]})
    )
    body = rig.make().json()
    assert body["checked"] == "none" and body["flagged"] == 1  # a doubt is kept, but not "checked"
    assert body["fields"]["question"][0]["note"] == "No"
    assert [s["text"] for s in body["fields"]["findings"]] == [
        "Bedtimes that varied went with 31% more attention errors.",
        "Timed light reduced drift.",
    ]


def test_without_a_second_reader_the_card_is_saved_not_double_checked(rig: Rig) -> None:
    body = rig.make().json()
    assert body["checked"] == "none"
    assert saved(rig.supabase)[0]["checked"] == "none"


def test_too_much_text_for_one_call_skips_the_check_not_the_card(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    checker = rig.check_with(json.dumps({"verdicts": []}))
    monkeypatch.setattr(cards, "too_big", lambda _items: True)  # pyright: ignore[reportUnknownLambdaType, reportUnknownArgumentType]
    assert rig.make().json()["checked"] == "none"
    assert checker.seen == []


def test_a_card_with_nothing_in_it_is_not_sent_to_the_second_reader(rig: Rig) -> None:
    rig.says(model_card())
    checker = rig.check_with(json.dumps({"verdicts": []}))
    assert rig.make().json()["status"] == "empty"
    assert checker.seen == []


def test_the_second_reader_runs_after_the_code_checks_on_what_is_left(rig: Rig) -> None:
    rig.says(
        model_card(
            findings=[
                sentence("Bedtimes varied by 99% here.", 1),
                sentence("Timed light reduced drift.", 2),
            ]
        )
    )
    checker = rig.check_with(json.dumps({"verdicts": []}))
    rig.make()
    text = checker.seen[0].messages[-1].content
    assert (
        "99%" not in text and "Timed light reduced drift." in text
    )  # the removed one is not asked


def test_the_whole_card_still_shows_the_step_order(rig: Rig) -> None:
    rig.check_with(json.dumps({"verdicts": []}))
    rig.make()
    assert rig.steps[-4:] == ["model", "verify", "second", "save"]
