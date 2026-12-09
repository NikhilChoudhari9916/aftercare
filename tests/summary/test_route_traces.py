"""The pages built by code alone record one step each, named after their workflow (ADR-0064)."""

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.models import TraceStep
from app.summary.reminder_time import TimeGuess
from tests.fakes import FakeLLM
from tests.summary.test_plan_routes import good_plan, schedule


def request_for(kind: str, client: TestClient, patient_id: str, llm: FakeLLM):
    base = f"/patients/{patient_id}"
    if kind == "summary":
        return client.get(f"{base}/summary")
    if kind == "schedule":
        return client.get(f"{base}/schedule")
    if kind == "plan":
        return client.put(f"{base}/plan", json=good_plan(schedule(client, patient_id)))
    if kind == "calendar":
        return client.get(f"{base}/schedule.ics")
    if kind == "reminder_time":
        llm.queue_extraction(TimeGuess(time="07:30"))
        return client.post(f"{base}/reminder-time", json={"slot": "MORNING", "text": "7:30"})
    if kind == "visit_prep":
        return client.get(f"{base}/visit-prep")
    return client.get(f"{base}/memory")


@pytest.mark.parametrize(
    "kind", ["summary", "schedule", "plan", "calendar", "reminder_time", "visit_prep", "memory"]
)
def test_each_code_only_page_records_one_step(
    kind: str, client: TestClient, confirmed_patient: str, llm: FakeLLM, db: Session
):
    response = request_for(kind, client, confirmed_patient, llm)

    assert response.status_code < 300
    request_id = response.headers["x-request-id"]
    found = db.exec(select(TraceStep).where(TraceStep.request_id == request_id)).all()
    steps = [step for step in found if not step.step.startswith("model:")]  # their own test
    assert [(step.step, step.status) for step in steps] == [(kind, "ok")]
    assert steps[0].patient_id == confirmed_patient


def test_the_reminder_time_model_call_is_its_own_step(
    client: TestClient, confirmed_patient: str, llm: FakeLLM, db: Session
):
    llm.queue_extraction(TimeGuess(time="07:30"))
    response = client.post(
        f"/patients/{confirmed_patient}/reminder-time", json={"slot": "MORNING", "text": "7:30"}
    )

    request_id = response.headers["x-request-id"]
    steps = db.exec(select(TraceStep).where(TraceStep.request_id == request_id)).all()
    assert sorted(step.step for step in steps) == ["model:reminder_time", "reminder_time"]
