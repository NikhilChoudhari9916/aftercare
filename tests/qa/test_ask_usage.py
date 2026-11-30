"""Every model call behind one question is counted for that patient (ADR-0055)."""

from collections import Counter

from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.models import LLMUsage
from tests.fakes import FakeLLM
from tests.qa.test_ask_api import (  # noqa: F401  (the fixture is used by every test here)
    ask,
    cited_answer,
    pretend_outside,
    script_question,
)


def purposes(db: Session, patient_id: str) -> Counter:
    db.expire_all()
    found = db.exec(select(LLMUsage).where(LLMUsage.patient_id == patient_id)).all()
    return Counter(row.purpose for row in found)


def test_one_question_counts_the_three_safety_runs_the_router_and_the_agent_steps(
    client: TestClient, confirmed_patient: str, llm: FakeLLM, db: Session
):
    _, answer = cited_answer(db, confirmed_patient)
    script_question(llm, answer)

    assert ask(client, confirmed_patient, "What dose of furosemide is listed?").status_code == 200

    counted = purposes(db, confirmed_patient)
    assert counted["safety_classifier"] == 3
    assert counted["router"] == 1
    assert counted["agent"] == 2  # one search step, one answer step
    rows = db.exec(select(LLMUsage).where(LLMUsage.patient_id == confirmed_patient)).all()
    assert {row.user_id for row in rows} != {None}  # tied to the person who asked
    assert all(row.input_tokens > 0 and row.cost_micro_usd is not None for row in rows)


def test_an_emergency_the_keyword_rules_catch_makes_no_model_call_and_no_usage(
    client: TestClient, confirmed_patient: str, db: Session
):
    before = purposes(db, confirmed_patient)  # the fixture's own upload is already counted

    ask(client, confirmed_patient, "my chest hurts really badly")

    assert purposes(db, confirmed_patient) == before


def test_every_usage_row_carries_the_id_of_the_patient_who_asked(
    client: TestClient, confirmed_patient: str, llm: FakeLLM, db: Session
):
    _, answer = cited_answer(db, confirmed_patient)
    script_question(llm, answer)
    ask(client, confirmed_patient)

    db.expire_all()
    assert {row.patient_id for row in db.exec(select(LLMUsage)).all()} == {confirmed_patient}
