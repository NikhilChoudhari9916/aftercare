"""A conversational list request must keep the complete original medicine table."""

import pytest

from app.agents.question_graph import Route
from app.qa.medicine_answers import medicine_question
from app.safety.messages import TIER1_MESSAGE
from tests.qa.test_ask_api import ask, pretend_outside  # noqa: F401
from tests.qa.test_medicine_list_answers import script_list_question

QUESTION = "What are my pills. Can you remind me"


@pytest.mark.parametrize(
    "question",
    [
        QUESTION,
        "What are my pills? Can you remind me?",
        "What are my pills can you remind me",
        "What pills am I taking?",
        "List my pills",
        "What are my meds. Could you please remind me?",
    ],
)
def test_conversational_pill_list_is_recognised(question):
    assert medicine_question(question) == "list"


@pytest.mark.parametrize(
    "question",
    [
        "What are my pills for?",
        "What are my pills. Should I double them?",
        "What are my pills. I have chest pain",
        "Can you remind me to take two pills?",
        "What are my pills. Can you remind me to stop one?",
        "What are my pills. Can you remind me? Also change my dose.",
    ],
)
def test_additional_clinical_requests_are_not_discarded_as_a_polite_list_suffix(question):
    assert medicine_question(question) is None


@pytest.mark.parametrize("agent_fails", [False, True])
def test_model_mode_replaces_an_incomplete_or_failed_pills_reply_with_all_original_rows(
    client, db, confirmed_patient, llm, agent_fails
):
    script_list_question(
        llm, db, confirmed_patient, name_every_medicine=False, agent_fails=agent_fails
    )
    response = ask(client, confirmed_patient, QUESTION)
    assert response.status_code == 200
    body = response.json()
    assert body["outcome"] == "answered"
    assert any(call.get("schema") is Route for call in llm.calls)
    for name in (
        "furosemide",
        "metoprolol",
        "potassium",
        "lisinopril",
        "acetaminophen",
        "amlodipine",
    ):
        assert name in body["answer"]
    assert "**amlodipine** — marked **STOPPED**" in body["answer"]
    assert len(body["citations"]) == len(body["evidence"]) == 6
    assert {c["id"] for c in body["citations"]} == {e["id"] for e in body["evidence"]}
    assert "I couldn't verify a fuller answer" not in body["answer"]


def test_emergency_still_precedes_a_conversational_list_request(client, confirmed_patient):
    body = ask(client, confirmed_patient, QUESTION + ". I have chest pain").json()
    assert body["outcome"] == "emergency" and body["answer"] == TIER1_MESSAGE
    assert body["evidence"] == []
