"""The original wording shown beneath an answer (ADR-0059)."""

from ui.api_client import Answer
from ui.content import EVIDENCE_TITLE, evidence_heading


def test_an_answer_without_evidence_still_reads_as_before():
    answer = Answer.model_validate({"answer": "Hi.", "tier": 3, "outcome": "answered"})

    assert answer.evidence == []


def test_an_answer_carries_its_original_passages():
    answer = Answer.model_validate(
        {
            "answer": "Take it in the evening. [D1]",
            "tier": 3,
            "outcome": "answered",
            "evidence": [{"id": "D1", "page": 2, "text": "Take tablet A in the evening."}],
        }
    )

    assert (answer.evidence[0].page, answer.evidence[0].text) == (
        2,
        "Take tablet A in the evening.",
    )


def test_the_heading_names_the_page_and_the_title_invites_the_patient_to_look():
    assert evidence_heading(2) == "From your papers, page 2"
    assert EVIDENCE_TITLE == "See the original wording in your papers"
