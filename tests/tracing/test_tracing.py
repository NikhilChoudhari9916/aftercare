"""Step traces: names, statuses, times and error categories, never patient text (ADR-0064)."""

import threading

import pytest
from sqlalchemy.engine import Engine
from sqlmodel import Session, select

from app.db import make_engine
from app.deadline import DeadlinePassed
from app.llm import LLMError, LLMUnavailable
from app.models import Patient, RequestTrace, TraceStep, User
from app.tracing import TraceBuffer, current_trace, flush, trace_step


@pytest.fixture
def buffer():
    buffer = TraceBuffer("req-test-0001")
    token = current_trace.set(buffer)
    yield buffer
    current_trace.reset(token)


def test_trace_step_records_name_status_and_time(buffer: TraceBuffer):
    with trace_step("router"):
        pass

    [(seq, record)] = buffer.steps()
    assert seq == 1
    assert record.step == "router"
    assert record.status == "ok"
    assert record.ms >= 0
    assert record.error_category is None


@pytest.mark.parametrize(
    ("error", "category"),
    [
        (DeadlinePassed("the question ran out of time"), "deadline"),
        (LLMUnavailable("APITimeoutError"), "timeout"),
        (TimeoutError(), "timeout"),
        (LLMError("request rejected (400)"), "model_error"),
        (LLMUnavailable("server error 529"), "model_error"),
        (ValueError("could hold patient words"), "internal_error"),
    ],
)
def test_trace_step_records_error_category_and_reraises(
    buffer: TraceBuffer, error: Exception, category: str
):
    with pytest.raises(type(error)), trace_step("agent"):
        raise error

    [(_, record)] = buffer.steps()
    assert record.status == "error"
    assert record.error_category == category


def test_the_caller_can_set_a_status(buffer: TraceBuffer):
    with trace_step("fallback") as record:
        record.status = "fallback"

    assert buffer.steps()[0][1].status == "fallback"


def test_trace_step_without_a_buffer_does_nothing():
    assert current_trace.get() is None
    with trace_step("router") as record:
        record.status = "ok"  # still usable, just not kept


def test_an_explicit_buffer_wins_over_the_context(buffer: TraceBuffer):
    other = TraceBuffer("req-other-0001")
    with trace_step("job:extract", buffer=other):
        pass

    assert buffer.steps() == []
    assert [record.step for _, record in other.steps()] == ["job:extract"]


def test_buffer_is_safe_across_threads():
    buffer = TraceBuffer("req-threads-01")

    def work() -> None:
        for _ in range(50):
            with trace_step("model:agent", buffer=buffer):
                pass

    threads = [threading.Thread(target=work) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    seqs = [seq for seq, _ in buffer.steps()]
    assert sorted(seqs) == list(range(1, 401))


def test_take_steps_clears_but_keeps_counting():
    buffer = TraceBuffer("req-take-0001")
    with trace_step("job:ingest", buffer=buffer):
        pass
    assert [seq for seq, _ in buffer.take_steps()] == [1]
    with trace_step("job:extract", buffer=buffer):
        pass
    assert [seq for seq, _ in buffer.take_steps()] == [2]


def _filled_buffer() -> TraceBuffer:
    buffer = TraceBuffer("req-flush-0001")
    buffer.patient_id = "patient-1"
    buffer.user_id = "user-1"
    buffer.workflow = "ask"
    buffer.route = "/patients/{patient_id}/ask"
    buffer.method = "POST"
    buffer.outcome = "answered"
    with trace_step("router", buffer=buffer):
        pass
    with trace_step("model:agent", buffer=buffer) as record:
        record.input_tokens, record.output_tokens = 10, 5
    return buffer


def test_flush_writes_request_and_steps_in_one_commit(engine: Engine):
    with Session(engine) as db:  # a patient that still exists keeps its ID on the rows
        db.add(User(id="user-1", google_sub="sub-1", email="u@example.com", display_name="U"))
        db.commit()
        db.add(Patient(id="patient-1", owner_user_id="user-1"))
        db.commit()
    flush(engine, _filled_buffer(), http_status=200, total_ms=12, write_request=True)

    with Session(engine) as db:
        [request] = db.exec(select(RequestTrace)).all()
        steps = db.exec(select(TraceStep).order_by(TraceStep.seq)).all()
    assert request.id == "req-flush-0001"
    assert (request.workflow, request.http_status, request.total_ms) == ("ask", 200, 12)
    assert (request.patient_id, request.user_id, request.outcome) == (
        "patient-1",
        "user-1",
        "answered",
    )
    assert [step.step for step in steps] == ["router", "model:agent"]
    assert {step.request_id for step in steps} == {"req-flush-0001"}
    assert {step.patient_id for step in steps} == {"patient-1"}
    assert (steps[1].input_tokens, steps[1].output_tokens) == (10, 5)


def test_flush_without_the_request_row_writes_only_steps(engine: Engine):
    flush(engine, _filled_buffer(), http_status=None, total_ms=None, write_request=False)

    with Session(engine) as db:
        assert db.exec(select(RequestTrace)).all() == []
        assert len(db.exec(select(TraceStep)).all()) == 2


def test_flush_swallows_a_database_error():
    no_tables = make_engine("sqlite://")  # tables never created

    assert (
        flush(no_tables, _filled_buffer(), http_status=200, total_ms=1, write_request=True) is None
    )


def test_no_text_columns():
    # Every column is an ID, a fixed name, a number, a time or a category. A new free-text column
    # must be a deliberate change to this list (ADR-0064: no patient text in a trace).
    assert set(RequestTrace.model_fields) == {
        "id",
        "created_at",
        "workflow",
        "route",
        "method",
        "patient_id",
        "user_id",
        "http_status",
        "outcome",
        "error_category",
        "total_ms",
    }
    assert set(TraceStep.model_fields) == {
        "id",
        "request_id",
        "patient_id",
        "created_at",
        "seq",
        "step",
        "status",
        "error_category",
        "attempt",
        "ms",
        "input_tokens",
        "output_tokens",
    }
