"""The scripted demo Ask model: answers a full question with no key and no cost, on any thread."""

import json
import threading

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.agents.question_graph import Route
from app.models import QALog
from app.qa.routes import get_question_llm
from tests.demo_llm import DemoAskLLM
from tests.qa.test_ask_api import ask, pretend_outside  # noqa: F401  (autouse: keyword search)


@pytest.fixture
def demo(app: FastAPI) -> DemoAskLLM:
    model = DemoAskLLM(delay_s=0)
    app.dependency_overrides[get_question_llm] = lambda: model
    return model


def test_demo_ask_llm_gives_an_answered_question(
    client: TestClient, confirmed_patient: str, demo: DemoAskLLM, db: Session
):
    response = ask(client, confirmed_patient, "What dose of furosemide is listed?")

    assert response.status_code == 200
    body = response.json()
    assert body["outcome"] == "answered", body
    assert body["citations"]
    row = db.exec(select(QALog)).one()
    assert row.tool_calls == 1


def test_demo_ask_llm_is_safe_across_threads():
    """Eight questions' worth of calls at once on one shared model. (Driven directly: the test
    database is one in-memory connection, which cannot serve simultaneous requests.)"""
    model = DemoAskLLM(delay_s=0.01)
    passage = {"id": "D1", "text": "Take furosemide 40 mg once a day in the morning."}
    tool_result = {"ok": True, "data": {"passages": [passage]}}
    answers: list[str] = []
    barrier = threading.Barrier(8, timeout=10)

    def one_question() -> None:
        barrier.wait()
        assert model.complete(model="m", system="s", messages=[]).text == "TIER 3"
        route = model.extract(model="m", system="s", user="q", schema=Route)
        assert route.route == "MEDICINE"
        messages = [{"role": "user", "content": route.rewritten_question}]
        search = model.complete(model="m", system="s", messages=messages, tools=[{"name": "x"}])
        assert search.tool_calls[0].name == "search_patient_document"
        messages += [
            {"role": "assistant", "content": search.content},
            {
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": "demo-1",
                        "content": json.dumps(tool_result),
                    }
                ],
            },
        ]
        answers.append(
            model.complete(model="m", system="s", messages=messages, tools=[{"name": "x"}]).text
        )

    threads = [threading.Thread(target=one_question) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert len(answers) == 8
    assert all("[D1]" in answer and "furosemide" in answer for answer in answers)
