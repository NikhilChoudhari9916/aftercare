"""A question that has run out of time ends in the safe fallback and calls no model (ADR-0058)."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from tests.fakes import FakeLLM
from tests.qa.test_ask_api import ask, pretend_outside  # noqa: F401  (the fixture applies here)


def with_deadline(app: FastAPI, settings: Settings, seconds: float) -> None:
    changed = settings.model_copy(update={"question_deadline_seconds": seconds})
    app.dependency_overrides[get_settings] = lambda: changed


def test_a_question_that_is_out_of_time_gets_the_safe_fallback_and_calls_no_model(
    app: FastAPI, client: TestClient, settings: Settings, confirmed_patient: str, llm: FakeLLM
):
    with_deadline(app, settings, 0.0)
    calls_before = len(llm.calls)

    response = ask(client, confirmed_patient, "What dose of furosemide is listed?")

    assert response.status_code == 200
    body = response.json()
    assert body["outcome"] == "fallback"
    assert body["tier"] == 2  # the safety check could not run, so the safer tier applies
    assert len(llm.calls) == calls_before  # no call was started past the deadline


def test_an_emergency_still_gets_the_fixed_911_words_when_the_deadline_has_passed(
    app: FastAPI, client: TestClient, settings: Settings, confirmed_patient: str
):
    with_deadline(app, settings, 0.0)

    body = ask(client, confirmed_patient, "my chest hurts really badly").json()

    assert body["outcome"] == "emergency"
    assert body["tier"] == 1
