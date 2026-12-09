"""Each model call is one trace step with its purpose, tokens and error category (ADR-0064)."""

import pytest
from sqlalchemy.engine import Engine
from sqlmodel import Session, select

from app.agents.question_graph import Route
from app.deadline import DeadlineLLM, DeadlinePassed
from app.llm import LLMResponse, LLMUnavailable, Usage
from app.models import LLMUsage
from app.tracing import TraceBuffer
from app.tracing_llm import TracingLLM
from app.usage import MeteredLLM, UsageRecorder
from tests.fakes import FakeLLM

ROUTE = Route(route="MEDICINE", rewritten_question="What is it for?", focus_medicine=None)


class Failing:
    def __init__(self, error: Exception) -> None:
        self.error = error

    def complete(self, **_kwargs) -> LLMResponse:
        raise self.error

    def extract(self, **_kwargs):
        raise self.error


class Counting:
    """Reports 10 input and 5 output tokens."""

    def extract(self, *, on_usage=None, **_kwargs):
        if on_usage is not None:
            on_usage(Usage(input_tokens=10, output_tokens=5, duration_ms=1))
        return ROUTE


def only_step(buffer: TraceBuffer):
    steps = buffer.steps()
    assert len(steps) == 1
    return steps[0][1]


def test_a_model_call_records_purpose_and_tokens():
    buffer = TraceBuffer("a" * 32)

    TracingLLM(Counting(), buffer).extract(model="m", system="s", user="u", schema=Route)

    step = only_step(buffer)
    assert (step.step, step.status) == ("model:router", "ok")
    assert (step.input_tokens, step.output_tokens) == (10, 5)


def test_a_passed_deadline_records_deadline():
    buffer = TraceBuffer("a" * 32)
    llm = TracingLLM(DeadlineLLM(FakeLLM(), deadline=0), buffer)

    try:
        llm.complete(model="m", system="s", messages=[])
    except DeadlinePassed as error:
        assert isinstance(error, LLMUnavailable)
    else:
        raise AssertionError("the deadline should have stopped the call")

    step = only_step(buffer)
    assert (step.step, step.status, step.error_category) == (
        "model:safety_classifier",
        "error",
        "deadline",
    )


def test_a_timeout_records_timeout():
    buffer = TraceBuffer("a" * 32)
    llm = TracingLLM(Failing(LLMUnavailable("APITimeoutError")), buffer)

    with pytest.raises(LLMUnavailable):
        llm.complete(model="m", system="s", messages=[], tools=[{"name": "x"}])

    step = only_step(buffer)
    assert (step.step, step.error_category) == ("model:agent", "timeout")


def test_metered_llm_still_records_usage_when_an_on_usage_is_passed(engine: Engine):
    seen: list[Usage] = []
    metered = MeteredLLM(
        FakeLLM(extractions=[ROUTE]), UsageRecorder(engine), patient_id="p1", user_id=None
    )

    metered.extract(model="m", system="s", user="u", schema=Route, on_usage=seen.append)

    with Session(engine) as db:
        assert len(db.exec(select(LLMUsage)).all()) == 1
    assert len(seen) == 1
