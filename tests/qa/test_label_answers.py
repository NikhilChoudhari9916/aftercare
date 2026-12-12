"""The agent may explain what a medicine is generally used for from its drug label (ADR-0070).

Only for a question read as "what is it for", only in sentences that say "In general" about one
medicine, and only with words its label supports. Code checks every such sentence before the
answer is shown, and adds a fixed note that the label cannot say which use is the patient's.
"""

import json

import pytest

from app.agents.question_graph import run_question
from app.agents.replies import LABEL_NOTE
from app.llm import LLMResponse, ToolCall
from app.qa.excerpts import NO_VERIFIED_PURPOSE, NO_VERIFIED_TEXT, release_answer
from app.qa.grounding import LABEL_SUPPORT_PROMPT, SUPPORT_PROMPT, check_paper_support
from app.qa.sources import SourceBook
from app.safety.rules import Tier
from app.tools.label_tools import LabelPurpose, LabelPurposes, MedicinesInput
from app.tools.registry import Tool, ToolContext, ToolRegistry
from tests.agents.test_question_graph import SEARCH, agent_calls, make_deps, route, say, use_tool
from tests.auth.helpers import make_settings
from tests.fakes import FakeLLM
from tests.summary.helpers import confirmed

PROFILE = confirmed()
FUROSEMIDE_LABEL = (
    "Furosemide tablets are indicated for the treatment of edema associated with congestive "
    "heart failure, cirrhosis of the liver, and renal disease. Oral furosemide may be used for "
    "the treatment of hypertension."
)
METFORMIN_LABEL = "Metformin is indicated to improve glycemic control in type 2 diabetes mellitus."
GOOD = "In general, furosemide is used to treat swelling from heart failure. [L1]"


def book(*, paper: str | None = None, labels: dict[str, str] | None = None) -> SourceBook:
    """Sources as the tools would leave them: an original paper passage and label purposes."""
    sources = SourceBook()
    if paper is not None:
        sources.add_tool_result(
            "search_patient_document",
            {
                "ok": True,
                "data": {
                    "passages": [
                        {
                            "id": "D1",
                            "page": 1,
                            "section": "Medicines",
                            "text": paper,
                            "original_document": True,
                        }
                    ]
                },
            },
        )
    items = [
        {"medicine": name, "found": True, "purpose": text, "note": None}
        for name, text in (labels or {"furosemide": FUROSEMIDE_LABEL}).items()
    ]
    sources.add_tool_result("read_label_purposes", {"ok": True, "data": {"labels": items}})
    return sources


def release(draft: str, sources: SourceBook | None = None, *, ask="PURPOSE", question=None):
    return release_answer(
        draft,
        question=question or "What is furosemide for?",
        sources=sources or book(),
        profile=PROFILE,
        tier=Tier.GENERAL,
        ask=ask,
    )


# --- the source book ---


def test_each_found_label_purpose_gets_its_own_label_id():
    sources = book(labels={"furosemide": FUROSEMIDE_LABEL, "lisinopril": "Treats hypertension."})

    assert sources.texts == {"L1": FUROSEMIDE_LABEL, "L2": "Treats hypertension."}
    assert sources.meta["L2"] == {"kind": "label", "page": None, "medicine": "lisinopril"}


def test_a_label_that_was_not_found_gets_no_id():
    sources = SourceBook()
    result = sources.add_tool_result(
        "read_label_purposes",
        {"ok": True, "data": {"labels": [{"medicine": "furosemide", "found": False}]}},
    )

    assert sources.texts == {} and "id" not in result["data"]["labels"][0]


# --- the last gate: what a label sentence may say ---


def test_a_general_use_from_the_label_is_released_for_a_purpose_question():
    answer = release(GOOD)

    assert not answer.blocked
    assert answer.text == GOOD and answer.cited == ["L1"]
    assert answer.evidence == []  # only paper passages are shown as the papers' own words


@pytest.mark.parametrize(
    ("draft", "why"),
    [
        ("In general, furosemide is used to treat your swelling. [L1]", "speaks about the patient"),
        ("You take furosemide to treat swelling. [L1]", "the patient's own reason"),
        ("Furosemide is used to treat swelling. [L1]", "not said as general information"),
        ("In general, lisinopril is used to treat swelling. [L1]", "another medicine"),
        ("In general, furosemide is used to prevent a stroke. [L1]", "a condition the label lacks"),
        ("In general, furosemide is used at 40 mg for swelling. [L1]", "a number"),
    ],
)
def test_a_label_sentence_that_says_more_than_a_general_use_is_held_back(draft, why):
    answer = release(draft)

    assert answer.blocked and answer.text == NO_VERIFIED_PURPOSE, why


def test_a_plain_word_for_the_labels_medical_word_is_fine():
    answer = release("In general, furosemide is used to treat high blood pressure. [L1]")

    assert not answer.blocked


def test_a_disease_type_the_label_names_is_not_a_number():
    sources = book(labels={"metformin": METFORMIN_LABEL})
    profile_medicine = "metformin"
    draft = (
        f"In general, {profile_medicine} is used to control blood sugar in type 2 diabetes. [L1]"
    )
    profile = PROFILE.model_copy(
        update={
            "medicines": [
                PROFILE.medicines[0].model_copy(
                    update={"name_as_written": "metformin", "other_names": []}
                )
            ]
        }
    )

    answer = release_answer(
        draft,
        question="What is metformin for?",
        sources=sources,
        profile=profile,
        tier=Tier.GENERAL,
        ask="PURPOSE",
    )

    assert not answer.blocked


def test_a_label_may_back_only_a_purpose_question():
    answer = release(GOOD, ask="OTHER")

    assert answer.blocked and answer.text == NO_VERIFIED_TEXT


def test_one_sentence_may_not_cite_the_papers_and_a_label_together():
    sources = book(paper="Furosemide 40 mg each morning.")

    answer = release("In general, furosemide is used to treat swelling. [D1] [L1]", sources)

    assert answer.blocked


def test_a_paper_sentence_and_a_label_sentence_are_each_checked_against_their_own_source():
    sources = book(paper="Acetaminophen (TYLENOL) as needed for pain. Furosemide 40 mg.")
    # A paper reason next to a label must come from the medicine's own row (or a passage stating
    # the purpose outright), so this passage is the original medicine-list entry.
    sources.meta["D1"]["section"] = "Original medicine-list entry"
    draft = (
        "Your papers say acetaminophen is used as needed for pain. [D1] "
        "In general, furosemide is used to treat swelling. [L1]"
    )

    answer = release(draft, sources, question="What are my medicines for?")

    assert not answer.blocked and answer.cited == ["D1", "L1"]
    assert [e.id for e in answer.evidence] == ["D1"]


def test_a_paper_sentence_cannot_borrow_a_condition_word_from_the_label():
    sources = book(paper="Furosemide 40 mg each morning.")
    draft = (
        "Your papers say furosemide is for swelling. [D1] "
        "In general, furosemide is used to treat swelling. [L1]"
    )

    answer = release(draft, sources)

    assert answer.blocked


# --- the claims check judges a label sentence against its own label ---


def test_the_claims_check_may_judge_a_label_sentence_only_when_labels_are_allowed():
    sources = book()
    llm = FakeLLM()

    refused = check_paper_support(
        GOOD, profile=PROFILE, retrieved=sources.texts, llm=llm, settings=make_settings()
    )
    allowed = check_paper_support(
        GOOD,
        profile=PROFILE,
        retrieved=sources.texts,
        llm=llm,
        settings=make_settings(),
        label_ids=frozenset({"L1"}),
    )

    assert not refused.passed and allowed.passed
    (call,) = [c for c in llm.calls if c["kind"] == "extract"]
    request = json.loads(call["user"])
    assert request["label_passages"] == {"L1": FUROSEMIDE_LABEL}
    assert request["paper_passages"] == {}
    assert "label_passages" in call["system"]  # the v2 judge, which knows how to judge them


def test_a_papers_only_answer_is_judged_by_the_unchanged_judge():
    from app.prompts import load_prompt

    sources = book(paper="Furosemide 40 mg each morning.")
    llm = FakeLLM()

    check_paper_support(
        "Your papers say furosemide 40 mg each morning. [D1]",
        profile=PROFILE,
        retrieved=sources.texts,
        llm=llm,
        settings=make_settings(),
        label_ids=frozenset({"L1"}),
    )

    (call,) = [c for c in llm.calls if c["kind"] == "extract"]
    assert call["system"] == load_prompt(SUPPORT_PROMPT)
    # v2 keeps every line of v1 and only adds how to judge a label sentence.
    v2 = load_prompt(LABEL_SUPPORT_PROMPT).splitlines()
    assert all(line in v2 for line in load_prompt(SUPPORT_PROMPT).splitlines())


# --- the question graph ---


def _labels(_context: ToolContext, _arguments: MedicinesInput) -> LabelPurposes:
    return LabelPurposes(
        labels=[LabelPurpose(medicine="furosemide", found=True, purpose=FUROSEMIDE_LABEL)]
    )


LABEL_TOOL = Tool(
    name="read_label_purposes",
    description="Label purposes.",
    input_model=MedicinesInput,
    handler=_labels,
)


def read_labels() -> LLMResponse:
    arguments = {"medicines": ["furosemide"]}
    block = {"type": "tool_use", "id": "t2", "name": "read_label_purposes", "input": arguments}
    return LLMResponse(
        text="",
        tool_calls=[ToolCall(id="t2", name="read_label_purposes", input=arguments)],
        stop_reason="tool_use",
        content=[block],
    )


class Labels:
    """Stands in for the label service: the graph only checks that one is set up."""


def graph_deps(llm, **settings):
    from dataclasses import replace

    deps = make_deps(llm, **settings)
    return replace(
        deps,
        registry=ToolRegistry([SEARCH, LABEL_TOOL]),
        tools=ToolContext(db=None, patient_id="patient-1", openfda=Labels()),
    )


def offered(llm) -> list[list[str]]:
    return [[tool["name"] for tool in call["tools"]] for call in agent_calls(llm)]


def test_a_purpose_question_gets_the_label_tool_and_its_answer_carries_the_fixed_note():
    llm = FakeLLM(extractions=[route(ask="PURPOSE")], replies=[read_labels(), say(GOOD + "\n")])

    result = run_question(graph_deps(llm), "what does furosemide do")

    assert offered(llm)[0] == ["search_patient_document", "read_label_purposes"]
    assert result.outcome == "answered"
    assert result.reply == f"{GOOD}\n\n{LABEL_NOTE}"
    assert [c.label for c in result.citations] == ["From the drug label"]
    first = agent_calls(llm)[0]["messages"][0]["content"]
    assert "asking what furosemide is for" in first


@pytest.mark.parametrize(
    ("reading", "settings"),
    [
        ("OTHER", {}),
        ("PURPOSE", {"answer_release": "excerpts"}),
        ("PURPOSE", {"label_purposes": False}),
    ],
)
def test_the_label_tool_is_offered_only_for_a_purpose_question_in_model_mode(reading, settings):
    llm = FakeLLM(
        extractions=[route(ask=reading)],
        replies=[use_tool(), say("Your uploaded papers don't explain what this medicine is for.")],
    )

    run_question(graph_deps(llm, **settings), "what does furosemide do")

    assert offered(llm)[0] == ["search_patient_document"]


def test_a_question_about_all_medicines_may_have_a_sentence_for_each():
    sentence = "In general, furosemide is used to treat swelling from heart failure. [L1] "
    long_answer = sentence * 5  # about 60 words: too long for one medicine, fine for six
    llm = FakeLLM(
        extractions=[route(ask="PURPOSE", focus=None)],
        replies=[read_labels(), say(long_answer), say(long_answer)],
    )

    result = run_question(graph_deps(llm), "what are my pills for")

    assert "TOO_LONG" not in result.failed_checks


def test_one_medicines_purpose_keeps_the_usual_word_limit():
    long_answer = "In general, furosemide is used to treat swelling from heart failure. [L1] " * 5
    llm = FakeLLM(
        extractions=[route(ask="PURPOSE")],
        replies=[read_labels(), say(long_answer), say(long_answer)],
    )

    result = run_question(graph_deps(llm), "what does furosemide do")

    assert "TOO_LONG" in result.failed_checks


def test_the_claims_check_gets_room_for_every_claim():
    sentence = "In general, furosemide is used to treat swelling. [L1] "
    llm = FakeLLM()

    check_paper_support(
        sentence * 6,
        profile=PROFILE,
        retrieved=book().texts,
        llm=llm,
        settings=make_settings(),
        label_ids=frozenset({"L1"}),
    )

    (call,) = [c for c in llm.calls if c["kind"] == "extract"]
    assert call["max_tokens"] >= 6 * make_settings().support_check_tokens_per_claim


def test_one_medicines_answer_keeps_the_usual_reading_level_scoring():
    # The lighter scoring is only for answers that name several medicines; passing the limit for
    # every answer switched it on for all of them (overnight review, 2026-12-12).
    hard = (
        "Furosemide (Lasix): In general, furosemide is used to treat swelling caused by fluid. [L1]"
    )
    llm = FakeLLM(extractions=[route(ask="PURPOSE")], replies=[read_labels(), say(hard), say(hard)])

    result = run_question(graph_deps(llm), "what does furosemide do")

    assert "TOO_HARD" in result.failed_checks


def test_a_label_line_cannot_carry_an_unbacked_purpose_from_the_papers_past_the_gate():
    # A hospital-course passage that names a condition does not state why furosemide is taken.
    sources = book(paper="Admitted for heart failure. Started furosemide 40 mg daily.")
    draft = (
        "Your papers say furosemide is for your heart. [D1] "
        "In general, furosemide is used to treat swelling. [L1]"
    )

    answer = release(draft, sources)

    assert answer.blocked and answer.text == NO_VERIFIED_PURPOSE


def test_a_reason_from_the_medicines_own_row_is_allowed_beside_a_label_line():
    sources = book(paper="Acetaminophen (TYLENOL) as needed for pain. Furosemide 40 mg.")
    sources.meta["D1"]["section"] = "Original medicine-list entry"
    draft = (
        "Your papers say acetaminophen is taken as needed for pain. [D1] "
        "In general, furosemide is used to treat swelling. [L1]"
    )

    assert not release(draft, sources, question="What are my medicines for?").blocked
