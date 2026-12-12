"""The router's and the planner's reading of a message (ADR-0070): what it asks, which medicine
it means, and whether that medicine is unclear. A model reads the meaning; code checks the medicine
it names against the patient's own papers and conversation."""

import pytest

from app.agents.plan import Plan, PlanPart, _merge_duplicates
from app.agents.question_graph import Route, build_question_graph
from app.agents.understanding import ASKS, grounded_focus, merged_ask, profile_medicine
from app.memory.session import Recall, Turn
from app.prompts import load_prompt
from tests.agents.keyed_llm import KeyedLLM
from tests.agents.test_orchestrator import deps as orchestrator_deps
from tests.agents.test_question_graph import GOOD, make_deps, say, scripted, use_tool
from tests.summary.helpers import confirmed

PROFILE = confirmed()


def turn(question: str, answer: str = "", focus: str | None = None) -> Turn:
    return Turn(question=question, answer=answer, focus_medicine=focus)


# --- code checks the medicine the model names ---


def test_a_medicine_the_message_names_is_kept_under_its_own_name():
    assert grounded_focus(PROFILE, "Lasix", "what does the lasix do", Recall()) == (
        "furosemide",
        False,
    )


def test_no_medicine_named_by_the_model_is_neither_kept_nor_a_guess():
    assert grounded_focus(PROFILE, None, "what are my pills for", Recall()) == (None, False)


def test_two_named_medicines_have_no_single_focus_whatever_the_model_said():
    question = "what are furosemide and lisinopril for"
    assert grounded_focus(PROFILE, "furosemide", question, Recall()) == (None, False)


def test_the_medicine_the_message_names_wins_over_the_models_spelling():
    assert grounded_focus(PROFILE, "lisinopril", "what is furosemide for", Recall()) == (
        "furosemide",
        False,
    )


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        ("acetaminophen, Tylenol", "acetaminophen"),  # a whole line of the medicine list
        ("Tylenol (acetaminophen)", "acetaminophen"),
        ("potassium chloride ER", "potassium chloride ER"),
        ("furosemide and lisinopril", None),  # two medicines are not one
        ("ibuprofen", None),
        ("", None),
    ],
)
def test_a_model_written_name_is_matched_to_the_profile(written, expected):
    assert profile_medicine(PROFILE, written) == expected


def test_a_medicine_from_the_conversation_may_be_written_as_its_whole_line():
    recall = Recall(turns=(turn("can I take furosemide at night"),))
    assert grounded_focus(PROFILE, "furosemide, Lasix", "what is it for", recall) == (
        "furosemide",
        False,
    )


@pytest.mark.parametrize(
    "recent",
    [
        turn("can I take furosemide at night"),
        turn("what changed?", "Your papers say furosemide went from 20 mg to 40 mg. [D1]"),
        turn("what is it for", focus="furosemide"),
    ],
)
def test_a_medicine_from_the_recent_conversation_is_kept(recent):
    recall = Recall(turns=(recent,))
    assert grounded_focus(PROFILE, "furosemide", "what is it for", recall) == (
        "furosemide",
        False,
    )


def test_one_of_two_medicines_from_the_last_turn_is_a_guess():
    recall = Recall(turns=(turn("Do I take furosemide and lisinopril together?"),))
    assert grounded_focus(PROFILE, "furosemide", "what is it for", recall) == (None, True)


def test_the_latest_turn_that_mentions_a_medicine_decides():
    recall = Recall(
        turns=(turn("can I take lisinopril at night"), turn("what is furosemide for"), turn("ok"))
    )
    assert grounded_focus(PROFILE, "furosemide", "when do I take it", recall) == (
        "furosemide",
        False,
    )
    assert grounded_focus(PROFILE, "lisinopril", "when do I take it", recall) == (None, True)


def test_in_one_part_it_may_mean_the_medicine_another_part_names():
    whole = "How much furosemide do I take? When do I take it?"
    earlier = Recall(turns=(turn("what is lisinopril for"),))
    assert grounded_focus(
        PROFILE, "furosemide", "When do I take it?", earlier, whole_message=whole
    ) == ("furosemide", False)
    two = "How much furosemide and lisinopril do I take? When do I take it?"
    assert grounded_focus(
        PROFILE, "furosemide", "When do I take it?", earlier, whole_message=two
    ) == (None, True)


def test_a_medicine_mentioned_nowhere_is_a_guess():
    # "water pill" is not among this patient's names for furosemide, so the model chose it from
    # what such medicines are usually used for. The caller then asks which medicine is meant.
    assert grounded_focus(PROFILE, "furosemide", "what is my water pill for", Recall()) == (
        None,
        True,
    )


def test_a_medicine_that_is_not_the_patients_is_a_guess():
    assert grounded_focus(PROFILE, "warfarin", "what is my blood thinner for", Recall()) == (
        None,
        True,
    )


def test_only_the_recent_turns_count():
    old = [turn("can I take furosemide at night")] + [turn("ok") for _ in range(4)]
    recall = Recall(turns=tuple(old))
    assert grounded_focus(PROFILE, "furosemide", "what is it for", recall) == (None, True)


# --- the schema the models fill in ---


@pytest.mark.parametrize("model", [Route, PlanPart])
def test_the_model_must_always_give_its_reading(model):
    required = model.model_json_schema()["required"]
    assert {"ask", "unclear_medicine", "focus_medicine"} <= set(required)
    assert model.model_json_schema()["properties"]["ask"]["enum"] == list(ASKS)


def test_code_and_tests_may_still_leave_the_reading_out():
    part = PlanPart(route="MEDICINE", question="q")
    assert (part.ask, part.unclear_medicine) == ("OTHER", False)


@pytest.mark.parametrize(
    ("asks", "expected"),
    [
        (["LIST", "LIST"], "LIST"),
        (["PURPOSE", "OTHER"], "PURPOSE"),
        (["OTHER", "PURPOSE"], "PURPOSE"),
        (["LIST", "OTHER"], "OTHER"),
        (["NEW", "LIST"], "OTHER"),
    ],
)
def test_joined_parts_keep_one_reading(asks, expected):
    assert merged_ask(asks) == expected


def test_joined_parts_keep_both_parts_reading():
    parts = [
        PlanPart(route="MEDICINE", question="what is furosemide for", ask="PURPOSE"),
        PlanPart(route="MEDICINE", question="and the dose", ask="OTHER", unclear_medicine=True),
    ]
    (joined,) = _merge_duplicates(parts)
    assert joined.question == "what is furosemide for and the dose"
    assert (joined.ask, joined.unclear_medicine) == ("PURPOSE", True)


# --- the reading reaches the question's state ---


def _final_state(deps, question):
    graph = build_question_graph(deps)
    return graph.invoke({"question": question, "started": deps.clock()})


def test_the_router_reading_is_kept_for_the_rest_of_the_question():
    question = "why do i take all these pills"
    reading = Route(
        route="MEDICINE", rewritten_question=question, focus_medicine=None, ask="PURPOSE"
    )
    llm = scripted(routes=[reading], replies=[use_tool(), say(GOOD)])

    state = _final_state(make_deps(llm), question)

    assert (state["ask"], state["understood_focus"], state["unclear_medicine"]) == (
        "PURPOSE",
        None,
        False,
    )


def test_a_guessed_medicine_marks_the_message_unclear():
    question = "what is my heart pill for"
    reading = Route(
        route="MEDICINE", rewritten_question=question, focus_medicine="furosemide", ask="PURPOSE"
    )
    llm = scripted(routes=[reading], replies=[use_tool(), say(GOOD)])

    state = _final_state(make_deps(llm), question)

    assert state["understood_focus"] is None and state["unclear_medicine"] is True


def test_a_one_part_plan_hands_its_reading_to_the_router_without_a_second_call():
    question = "what does the lasix do"
    plan = Plan(
        parts=[PlanPart(route="MEDICINE", question=question, focus_medicine="Lasix", ask="PURPOSE")]
    )
    llm = KeyedLLM(plan=plan, replies={question: [use_tool(), say(GOOD)]})

    state = _final_state(orchestrator_deps(llm), question)

    assert [c for c in llm.calls if c.get("schema") is Route] == []
    assert (state["ask"], state["understood_focus"]) == ("PURPOSE", "furosemide")


# --- the prompts ---


@pytest.mark.parametrize(
    ("new", "old"),
    [
        ("router_system_prompt_v3.txt", "router_system_prompt_v1.txt"),
        ("router_system_prompt_v4.txt", "router_system_prompt_v2.txt"),
        ("planner_system_prompt_v2.txt", "planner_system_prompt_v1.txt"),
    ],
)
def test_each_new_prompt_keeps_every_rule_of_the_one_before(new, old):
    # One idea per version: the reading is added, nothing is taken away. Example lines gain the
    # two new fields, so they are compared without them.
    added = load_prompt(new)
    for line in load_prompt(old).splitlines():
        assert line in added, line
    assert "ask:" in added and "unclear_medicine:" in added
