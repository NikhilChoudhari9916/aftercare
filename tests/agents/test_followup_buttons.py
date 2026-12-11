"""What happens when the patient taps a suggested question: the follow-up buttons under an answer
(SAFE_FOLLOWUPS, chosen by code) and the example buttons on the Ask page (ASK_EXAMPLES). A tap
sends the button's words as a new question, so each one must be safe to send as it is."""

import pytest

from app.agents.question_graph import run_question
from app.memory.session import Recall, Turn
from app.qa.followups import CARE_TEAM, GENERAL, ONE_MEDICINE, choose_followups
from app.qa.grounding import CLARIFY_MEDICINE, SAFE_FOLLOWUPS
from app.qa.references import REFERENCE
from app.safety.rules import Tier, apply_rules
from tests.agents.test_question_graph import (
    BAD,
    GOOD,
    GOOD_TIER2,
    agent_calls,
    make_deps,
    route,
    say,
    scripted,
    use_tool,
)
from tests.safety.helpers import CONTEXTS
from ui.content import ASK_EXAMPLES

BUTTONS = sorted(SAFE_FOLLOWUPS | set(ASK_EXAMPLES))
PRONOUN_BUTTONS = sorted(q for q in SAFE_FOLLOWUPS if REFERENCE.search(q))


def first_question_sent(llm) -> str:
    return agent_calls(llm)[0]["messages"][0]["content"]


# --- every button is safe to send as it is ---


@pytest.mark.parametrize("patient", sorted(CONTEXTS))
@pytest.mark.parametrize("button", BUTTONS)
def test_no_button_sets_off_a_safety_alert_by_itself(button, patient):
    # A tap is not a symptom: the fixed rules must leave it a general question, so a button
    # never turns into the 911 words or a "call your care team" lead on its own.
    assert apply_rules(button, CONTEXTS[patient]()).tier == Tier.GENERAL


def test_every_button_code_can_choose_is_in_the_allowed_list():
    assert set(CARE_TEAM + ONE_MEDICINE + GENERAL) <= SAFE_FOLLOWUPS


def test_every_one_medicine_button_names_its_medicine_with_a_reference_word():
    # Without "it" or "this medicine", a tap would reach the agent with no medicine at all.
    assert all(REFERENCE.search(q) for q in ONE_MEDICINE)


# --- a tap is asked about the right medicine, or asks which one ---


@pytest.mark.parametrize("button", PRONOUN_BUTTONS)
def test_a_pronoun_button_is_asked_about_the_medicine_from_the_last_answer(button):
    earlier = Turn("What dose of furosemide is listed?", "Your papers say 40 mg.")
    # The router works out "it" from the conversation (ADR-0070); code checks its medicine.
    reading = route(question=button, focus="furosemide")
    llm = scripted(routes=[reading], replies=[use_tool(), say(GOOD)])

    result = run_question(make_deps(llm, recall=Recall(turns=(earlier,))), button)

    assert first_question_sent(llm).startswith(REFERENCE.sub("furosemide", button))
    assert result.focus_medicine == "furosemide"


@pytest.mark.parametrize("button", PRONOUN_BUTTONS)
def test_a_pronoun_button_with_no_earlier_medicine_asks_which_one_instead_of_guessing(button):
    # Even a router that guesses a medicine cannot answer it: nothing mentioned one (ADR-0070).
    llm = scripted(routes=[route(question=button, focus="furosemide")])

    result = run_question(make_deps(llm), button)

    assert result.reply == CLARIFY_MEDICINE
    assert agent_calls(llm) == []  # code answers it: no agent


@pytest.mark.parametrize("button", PRONOUN_BUTTONS)
def test_a_pronoun_button_after_two_medicines_asks_which_one(button):
    earlier = Turn("Should I take furosemide and metoprolol together?", "Your papers say ...")
    llm = scripted(routes=[route(question=button, focus="furosemide")])

    result = run_question(make_deps(llm, recall=Recall(turns=(earlier,))), button)

    assert result.reply == CLARIFY_MEDICINE
    assert agent_calls(llm) == []


# --- code chooses the buttons; the model's own are ignored ---


def test_the_models_own_buttons_are_ignored():
    offered = "\n".join(f"- {q}" for q in [*sorted(SAFE_FOLLOWUPS), "Should I stop it?"])
    answer = GOOD.replace("- What changed?", offered)
    llm = scripted(routes=[route()], replies=[use_tool(), say(answer)])

    result = run_question(
        make_deps(llm, answer_release="excerpts"), "What dose of furosemide is listed?"
    )

    assert result.followups == list(ONE_MEDICINE)
    assert "Should I stop it?" not in result.followups


def test_an_answer_with_no_buttons_from_the_model_still_gets_them():
    answer = GOOD.split("<followups>")[0]
    llm = scripted(routes=[route()], replies=[use_tool(), say(answer)])

    result = run_question(
        make_deps(llm, answer_release="excerpts"), "What dose of furosemide is listed?"
    )

    assert result.followups == list(ONE_MEDICINE)


def test_a_care_team_answer_offers_the_911_question_first():
    llm = scripted(
        routes=[route("MEDICINE", "my ankles are swollen", None)],
        replies=[use_tool(), say(GOOD_TIER2)],
    )

    result = run_question(
        make_deps(llm, tier=Tier.CARE_TEAM, answer_release="excerpts"), "my ankles are swollen"
    )

    assert result.followups == list(CARE_TEAM)


def test_a_fallback_gets_no_buttons():
    llm = scripted(routes=[route()], replies=[use_tool(), say(BAD), say(BAD)])

    result = run_question(make_deps(llm), "what is furosemide for")

    assert result.outcome == "fallback"
    assert result.followups == []


@pytest.mark.parametrize(
    ("tier", "focus", "expected"),
    [
        (Tier.CARE_TEAM, "furosemide", CARE_TEAM),
        (Tier.GENERAL, "furosemide", ONE_MEDICINE),
        (Tier.GENERAL, None, GENERAL),
    ],
)
def test_the_buttons_follow_what_the_answer_was_about(tier, focus, expected):
    assert choose_followups("anything", tier=tier, focus_medicine=focus) == list(expected)


def test_the_question_just_asked_is_not_offered_again():
    buttons = choose_followups(" what changed? ", tier=Tier.GENERAL, focus_medicine=None)

    assert "What changed?" not in buttons
    assert buttons == [q for q in GENERAL if q != "What changed?"]
