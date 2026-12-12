"""A conversational list request must keep the complete original medicine table.

Which wordings ask for the list, and which also ask for something more (a dose, skipping), is
the router's reading (ADR-0070), measured live in tests/eval/understanding_cases.json (LI8, LI9,
MX1 to MX3). These tests check what the app does with that reading.
"""

import pytest

from app.agents.question_graph import Route
from app.safety.messages import TIER1_MESSAGE
from tests.qa.test_ask_api import ask, pretend_outside  # noqa: F401
from tests.qa.test_medicine_list_answers import script_list_question

QUESTION = "What are my pills. Can you remind me"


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
