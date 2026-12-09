"""A two-part question through /ask with the orchestrator on (ADR-0065): real database, real
search over the patient's own chunks, and a log row that holds no patient text."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.agents.plan import Plan, PlanPart
from app.agents.replies import OUT_OF_SCOPE_REPLY
from app.config import Settings
from app.models import QALog
from app.qa.routes import get_question_llm
from tests.agents.keyed_llm import KeyedLLM
from tests.auth.helpers import make_settings
from tests.qa.test_ask_api import ask, cited_answer, pretend_outside, reply, tool_call  # noqa: F401

DOSE_Q = "What dose of furosemide is listed?"
CAR_Q = "Can you help with my car insurance?"


@pytest.fixture
def settings(tmp_path) -> Settings:
    return make_settings(
        storage_dir=tmp_path / "storage", orchestrator=True, specialist_agents=True
    )


def test_a_two_part_question_is_answered_and_logged_without_text(
    app: FastAPI, client: TestClient, confirmed_patient: str, db: Session
):
    ref, answer = cited_answer(db, confirmed_patient)
    keyed = KeyedLLM(
        plan=Plan(
            parts=[
                PlanPart(route="MEDICINE", question=DOSE_Q, focus_medicine="furosemide"),
                PlanPart(route="OUT_OF_SCOPE", question=CAR_Q),
            ]
        ),
        replies={
            "triage reader": [reply("TIER 3")] * 3,
            DOSE_Q: [tool_call("furosemide"), reply(answer)],
        },
    )
    app.dependency_overrides[get_question_llm] = lambda: keyed

    response = ask(client, confirmed_patient, f"{DOSE_Q} {CAR_Q}")

    assert response.status_code == 200
    body = response.json()
    assert body["outcome"] == "answered"
    assert body["answer"].endswith(OUT_OF_SCOPE_REPLY)
    assert [c["id"] for c in body["citations"]] == [ref]
    row = db.exec(select(QALog)).one()
    assert row.task == "MULTI:MEDICINE+OUT_OF_SCOPE"
    stored = " ".join(str(value) for value in row.model_dump().values()).casefold()
    assert "furosemide" not in stored and "insurance" not in stored
