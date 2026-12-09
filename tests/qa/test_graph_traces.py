"""Step traces for the question and upload graphs (ADR-0064): node names, statuses, attempts."""

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.agents.upload_graph import iter_upload
from app.config import Settings
from app.models import TraceStep
from app.tools.registry import ToolRegistry
from app.tracing import TraceBuffer
from tests.fakes import FakeLLM
from tests.qa.test_ask_api import (
    ask,
    cited_answer,
    pretend_outside,  # noqa: F401  (autouse: the fake model and keyword search)
    reply,
    script_question,
)
from tests.samples import PATIENT1_PDF, patient1_profile

BAD = "Your discharge papers say to take **furosemide, 40 mg, once a day in the morning**. [D99]"


def steps_of(db: Session, response) -> list[TraceStep]:
    request_id = response.headers["x-request-id"]
    rows = db.exec(select(TraceStep).where(TraceStep.request_id == request_id)).all()
    return sorted(rows, key=lambda row: row.seq)


def test_an_answered_question_records_each_node_in_order(
    client: TestClient, confirmed_patient: str, llm: FakeLLM, db: Session
):
    _, answer = cited_answer(db, confirmed_patient)
    script_question(llm, answer)

    steps = steps_of(db, ask(client, confirmed_patient, "What dose of furosemide is listed?"))

    graph_steps = [step.step for step in steps if not step.step.startswith("model:")]
    assert graph_steps == [
        "safety_rules",
        "safety_gate",
        "load_context",
        "router",
        "agent",
        "tool:search_patient_document",
        "tools",
        "agent",
        "validators",
        "finalize",
    ]
    assert {step.status for step in steps} == {"ok"}
    assert all(step.patient_id == confirmed_patient for step in steps)


def test_a_failed_check_records_retry_then_a_second_attempt(
    client: TestClient, confirmed_patient: str, llm: FakeLLM, db: Session
):
    _, answer = cited_answer(db, confirmed_patient)
    script_question(llm, BAD)
    llm.queue_reply(reply(answer))

    steps = steps_of(db, ask(client, confirmed_patient))

    names = [step.step for step in steps]
    retry = steps[names.index("retry")]
    assert retry.status == "retry"
    first_check = steps[names.index("validators")]
    assert first_check.error_category == "validation_failed" and first_check.status == "ok"
    later_agents = [step for step in steps[names.index("retry") :] if step.step == "agent"]
    assert later_agents and later_agents[0].attempt == 2
    assert names[-1] == "finalize"


def test_two_failed_checks_record_fallback(
    client: TestClient, confirmed_patient: str, llm: FakeLLM, db: Session
):
    script_question(llm, BAD)
    llm.queue_reply(reply(BAD))

    steps = steps_of(db, ask(client, confirmed_patient))

    assert steps[-1].step == "fallback" and steps[-1].status == "fallback"


def test_a_tool_that_raises_is_recorded_and_the_question_still_ends_safely(
    client: TestClient,
    confirmed_patient: str,
    llm: FakeLLM,
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
):
    def broken(*_args, **_kwargs):
        raise RuntimeError("the search index is gone")

    monkeypatch.setattr(ToolRegistry, "run", broken)
    script_question(llm, BAD)
    llm.queue_reply(reply(BAD))

    response = ask(client, confirmed_patient)

    assert response.status_code == 200
    assert response.json()["outcome"] == "fallback"
    tool_steps = [step for step in steps_of(db, response) if step.step.startswith("tool:")]
    assert tool_steps
    assert (tool_steps[0].status, tool_steps[0].error_category) == ("error", "internal_error")


def test_a_tool_that_reports_a_failure_is_a_tool_error(
    client: TestClient,
    confirmed_patient: str,
    llm: FakeLLM,
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(ToolRegistry, "run", lambda *_a, **_k: {"ok": False, "error": "no"})
    script_question(llm, BAD)
    llm.queue_reply(reply(BAD))

    steps = steps_of(db, ask(client, confirmed_patient))

    tool_step = next(step for step in steps if step.step.startswith("tool:"))
    assert (tool_step.status, tool_step.error_category) == ("error", "tool_error")


def test_the_upload_graph_records_job_steps():
    buffer = TraceBuffer("a" * 32)
    llm = FakeLLM(extractions=[patient1_profile()])

    list(iter_upload(llm, Settings(), PATIENT1_PDF.read_bytes(), trace=buffer))

    assert [record.step for _, record in buffer.steps()] == [
        "job:ingest",
        "job:extract",
        "job:check_quotes",
        "job:normalize",
    ]
