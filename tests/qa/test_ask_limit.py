"""The Ask limit: too many questions at once get a fast, care-team-led busy reply (ADR-0064)."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session

from app.models import RequestTrace
from app.qa.ask_limit import BUSY_MESSAGE, AskLimit, get_ask_limit
from app.qa.care_lead import care_team_lead
from app.safety.messages import TIER1_MESSAGE
from app.summary.profile import load_confirmed_profile
from tests.fakes import FakeLLM
from tests.qa.test_ask_api import (  # noqa: F401  (autouse: the fake model and keyword search)
    ask,
    cited_answer,
    pretend_outside,
    script_question,
)


@pytest.fixture
def limit(app: FastAPI) -> AskLimit:
    one = AskLimit(1)
    app.dependency_overrides[get_ask_limit] = lambda: one
    return one


def test_a_second_question_while_one_runs_gets_busy(
    client: TestClient, confirmed_patient: str, llm: FakeLLM, db: Session, limit: AskLimit
):
    assert limit.try_enter()  # another question is running
    calls = len(llm.calls)

    response = ask(client, confirmed_patient)

    assert response.status_code == 503
    detail = response.json()["detail"]
    lead = care_team_lead(load_confirmed_profile(db, confirmed_patient))
    assert detail == f"{lead}\n\n{BUSY_MESSAGE}"
    assert len(llm.calls) == calls  # no classifier, no router, no agent
    db.expire_all()
    trace = db.get(RequestTrace, response.headers["x-request-id"])
    assert (trace.error_category, trace.http_status) == ("busy", 503)


def test_a_keyword_emergency_still_gets_911_when_full(
    client: TestClient, confirmed_patient: str, limit: AskLimit
):
    assert limit.try_enter()

    response = ask(client, confirmed_patient, "my chest hurts really badly")

    assert response.status_code == 200
    assert response.json()["answer"] == TIER1_MESSAGE


def test_the_slot_comes_back_after_an_answer(
    client: TestClient, confirmed_patient: str, llm: FakeLLM, db: Session, limit: AskLimit
):
    _, answer = cited_answer(db, confirmed_patient)
    script_question(llm, answer)
    assert ask(client, confirmed_patient).status_code == 200

    assert limit.try_enter()


def test_the_slot_comes_back_after_an_error(
    client: TestClient,
    confirmed_patient: str,
    limit: AskLimit,
    monkeypatch: pytest.MonkeyPatch,
):
    def broken(*_args, **_kwargs):
        raise RuntimeError("the graph broke")

    monkeypatch.setattr("app.qa.routes.run_question", broken)

    with pytest.raises(RuntimeError):
        ask(client, confirmed_patient)

    assert limit.try_enter()


def test_the_limit_refuses_only_beyond_its_size():
    two = AskLimit(2)
    assert two.try_enter() and two.try_enter()
    assert not two.try_enter()
    two.leave()
    assert two.try_enter()


def test_the_slot_comes_back_even_if_recording_the_limit_step_fails(
    client: TestClient,
    confirmed_patient: str,
    limit: AskLimit,
    monkeypatch: pytest.MonkeyPatch,
):
    import contextlib

    import app.qa.routes as routes

    real = routes.trace_step

    @contextlib.contextmanager
    def failing_after(step: str, **kwargs):
        with real(step, **kwargs) as record:
            yield record
        if step == "ask_limit":
            raise RuntimeError("the trace could not be recorded")

    monkeypatch.setattr(routes, "trace_step", failing_after)

    with pytest.raises(RuntimeError):
        ask(client, confirmed_patient)

    assert limit.try_enter()
