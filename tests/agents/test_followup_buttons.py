"""What happens when the patient taps a suggested question: the follow-up buttons under an answer
(SAFE_FOLLOWUPS) and the example buttons on the Ask page (ASK_EXAMPLES). A tap sends the button's
words as a new question, so each one must be safe to send as it is."""

import pytest

from app.agents.question_graph import run_question
from app.memory.session import Recall, Turn
from app.qa.grounding import CLARIFY_MEDICINE, SAFE_FOLLOWUPS
from app.safety.rules import Tier, apply_rules
from tests.agents.test_question_graph import (
    GOOD,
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
PRONOUN_BUTTONS = ["When do I take it?", "When do my papers say to take it?"]


def first_question_sent(llm) -> str:
    return agent_calls(llm)[0]["messages"][0]["content"]


@pytest.mark.parametrize("patient", sorted(CONTEXTS))
@pytest.mark.parametrize("button", BUTTONS)
def test_no_button_sets_off_a_safety_alert_by_itself(button, patient):
    # A tap is not a symptom: the fixed rules must leave it a general question, so a button
    # never turns into the 911 words or a "call your care team" lead on its own.
    assert apply_rules(button, CONTEXTS[patient]()).tier == Tier.GENERAL


def test_every_pronoun_button_is_in_the_allowed_list():
    assert set(PRONOUN_BUTTONS) <= SAFE_FOLLOWUPS


@pytest.mark.parametrize("button", PRONOUN_BUTTONS)
def test_a_pronoun_button_is_asked_about_the_medicine_from_the_last_answer(button):
    earlier = Turn("What dose of furosemide is listed?", "Your papers say 40 mg.")
    llm = scripted(routes=[route(question=button, focus=None)], replies=[use_tool(), say(GOOD)])

    result = run_question(make_deps(llm, recall=Recall(turns=(earlier,))), button)

    assert first_question_sent(llm).startswith(button.replace("it?", "furosemide?"))
    assert result.focus_medicine == "furosemide"


@pytest.mark.parametrize("button", PRONOUN_BUTTONS)
def test_a_pronoun_button_with_no_earlier_medicine_asks_which_one_instead_of_guessing(button):
    llm = scripted()

    result = run_question(make_deps(llm), button)

    assert result.reply == CLARIFY_MEDICINE
    assert llm.calls == []  # code answers it: no router, no agent


@pytest.mark.parametrize("button", PRONOUN_BUTTONS)
def test_a_pronoun_button_after_two_medicines_asks_which_one(button):
    earlier = Turn("Should I take furosemide and metoprolol together?", "Your papers say ...")
    llm = scripted()

    result = run_question(make_deps(llm, recall=Recall(turns=(earlier,))), button)

    assert result.reply == CLARIFY_MEDICINE
    assert llm.calls == []


def test_at_most_three_buttons_are_shown_and_only_allowed_ones():
    offered = "\n".join(f"- {q}" for q in [*sorted(SAFE_FOLLOWUPS), "Should I stop it?"])
    answer = GOOD.replace("- What changed?", offered)
    llm = scripted(routes=[route()], replies=[use_tool(), say(answer)])

    result = run_question(
        make_deps(llm, answer_release="excerpts"), "What dose of furosemide is listed?"
    )

    assert len(result.followups) == 3
    assert set(result.followups) <= SAFE_FOLLOWUPS
