"""The Ask response carries the original passages beneath the model's answer (ADR-0059)."""

from fastapi.testclient import TestClient
from sqlmodel import Session

from tests.fakes import FakeLLM
from tests.qa.test_ask_api import (  # noqa: F401  (the fixture applies to every test here)
    ask,
    cited_answer,
    pretend_outside,
    script_question,
)


def test_an_answer_comes_back_in_the_models_words_with_the_original_passage_as_evidence(
    client: TestClient, confirmed_patient: str, llm: FakeLLM, db: Session
):
    ref, answer = cited_answer(db, confirmed_patient)
    script_question(llm, answer)

    body = ask(client, confirmed_patient, "What dose of furosemide is listed?").json()

    assert body["outcome"] == "answered"
    assert body["answer"].startswith("Your discharge papers say to take")  # not an excerpt
    assert "Original document excerpt" not in body["answer"]
    assert [e["id"] for e in body["evidence"]] == [ref]
    evidence = body["evidence"][0]
    assert evidence["page"] >= 1 and "furosemide" in evidence["text"].casefold()


def test_an_emergency_carries_no_evidence(client: TestClient, confirmed_patient: str):
    body = ask(client, confirmed_patient, "my chest hurts really badly").json()

    assert body["outcome"] == "emergency" and body["evidence"] == []
