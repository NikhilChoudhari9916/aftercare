"""One question or upload is one request trace with all its steps and no patient text."""

from collections import Counter

from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.models import RequestTrace, TraceStep
from tests.auth.helpers import FakeProvider
from tests.documents.test_upload_api import owner, upload
from tests.fakes import FakeLLM
from tests.qa.test_ask_api import (  # noqa: F401  (the fixture is used by every test here)
    ask,
    cited_answer,
    pretend_outside,
    script_question,
)
from tests.samples import patient1_profile


def trace_of(db: Session, response) -> tuple[RequestTrace, list[TraceStep]]:
    db.expire_all()
    request_id = response.headers["x-request-id"]
    request = db.get(RequestTrace, request_id)
    steps = db.exec(select(TraceStep).where(TraceStep.request_id == request_id)).all()
    return request, sorted(steps, key=lambda step: step.seq)


def test_one_question_has_one_request_with_all_its_steps(
    client: TestClient, confirmed_patient: str, llm: FakeLLM, db: Session
):
    _, answer = cited_answer(db, confirmed_patient)
    script_question(llm, answer, focus=None)  # the question names no medicine

    request, steps = trace_of(db, ask(client, confirmed_patient, "What dose is listed?"))

    assert (request.workflow, request.outcome, request.http_status) == ("ask", "answered", 200)
    assert request.user_id is not None and request.patient_id == confirmed_patient
    models = Counter(step.step for step in steps if step.step.startswith("model:"))
    assert models["model:safety_classifier"] == 3
    assert models["model:router"] == 1
    assert models["model:agent"] == 2
    model_steps = [step for step in steps if step.step.startswith("model:")]
    assert all(step.input_tokens == 100 and step.output_tokens == 20 for step in model_steps)
    assert len({step.seq for step in steps}) == len(steps)


def test_a_keyword_emergency_records_rules_and_no_model_steps(
    client: TestClient, confirmed_patient: str, db: Session
):
    request, steps = trace_of(db, ask(client, confirmed_patient, "my chest hurts really badly"))

    assert request.outcome == "emergency"
    names = [step.step for step in steps]
    assert names[0] == "safety_rules"
    assert not [name for name in names if name.startswith("model:")]
    assert set(names) <= {"safety_rules", "alert_email"}  # the aide alert job, if any


def test_no_trace_row_contains_the_question_or_answer_words(
    client: TestClient, confirmed_patient: str, llm: FakeLLM, db: Session
):
    _, answer = cited_answer(db, confirmed_patient)
    script_question(llm, answer)

    ask(client, confirmed_patient, "What dose of furosemide is listed?")

    db.expire_all()
    rows = [*db.exec(select(RequestTrace)).all(), *db.exec(select(TraceStep)).all()]
    stored = " ".join(str(value) for row in rows for value in row.model_dump().values())
    assert "furosemide" not in stored.casefold()
    assert "dose" not in stored.casefold()
    assert "discharge papers say" not in stored.casefold()


def test_upload_steps_are_filed_under_the_upload_request(
    client: TestClient, provider: FakeProvider, llm: FakeLLM, db: Session
):
    patient_id = owner(client, provider)
    llm.queue_extraction(patient1_profile())

    request, steps = trace_of(db, upload(client, patient_id))

    assert request.workflow == "upload" and request.patient_id == patient_id
    names = [step.step for step in steps]
    assert "job:extract" in names and "model:upload_extract" in names
    assert all(step.patient_id == patient_id for step in steps)


def test_a_job_that_finishes_after_its_patient_was_deleted_stores_no_patient_id(
    client: TestClient, confirmed_patient: str, db: Session
):
    from app.tracing import StepRecord, TraceBuffer, flush

    buffer = TraceBuffer("c" * 32)
    buffer.patient_id = confirmed_patient
    buffer.add(StepRecord(step="job:extract"))
    assert client.delete(f"/patients/{confirmed_patient}?confirm=true").status_code == 200

    flush(db.get_bind(), buffer, http_status=None, total_ms=None, write_request=False)

    db.expire_all()
    step = db.exec(select(TraceStep).where(TraceStep.request_id == "c" * 32)).one()
    assert step.patient_id is None
