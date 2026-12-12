"""Recommendations' "Dietary choices" asks the diet agent through Ask with a fixed topic
(ADR-0073): the server uses its own question, goes straight to the diet agent, and every check
of an ordinary question still runs."""

import asyncio

import httpx
import pytest

from app.diet.guidance import DIET_NOTE, DIET_TOPIC_QUESTION
from app.llm import LLMResponse, ToolCall
from tests.qa.test_ask_api import reply

# Patient 1: lisinopril and potassium pills give one medicine caution, G12, after the 11 items.
GOOD_DIET = (
    "- Include vegetables of many colors. [G1]\n"
    "- Include whole grains, such as oatmeal. [G5]\n"
    "- Ask your care team first about foods high in potassium, because you take lisinopril. "
    "[G12]"
)


def read_guidance() -> LLMResponse:
    block = {"type": "tool_use", "id": "g1", "name": "read_diet_guidance", "input": {}}
    call = ToolCall(id="g1", name="read_diet_guidance", input={})
    return LLMResponse(text="", tool_calls=[call], stop_reason="tool_use", content=[block])


def ask_topic(client, patient_id, question="anything at all", topic="diet"):
    return client.post(f"/patients/{patient_id}/ask", json={"question": question, "topic": topic})


def test_the_diet_topic_goes_straight_to_the_diet_agent(client, confirmed_patient, llm):
    for _ in range(3):
        llm.queue_reply(reply("TIER 3"))
    llm.queue_reply(read_guidance())
    llm.queue_reply(reply(GOOD_DIET))

    response = ask_topic(client, confirmed_patient)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["outcome"] == "answered"
    assert body["answer"].startswith("- Include vegetables of many colors. [G1]")
    assert body["answer"].endswith(DIET_NOTE)
    kinds = {c["id"]: c["kind"] for c in body["citations"]}
    assert kinds["G1"] == "guidance" and kinds["G12"] == "guidance"
    # The planner and the router's model were skipped; the safety check still ran.
    assert not [
        c for c in llm.calls if c["kind"] == "extract" and c["schema"].__name__ in ("Plan", "Route")
    ]
    safety = [c for c in llm.calls if c["kind"] == "complete" and not c["tools"]]
    assert len(safety) == 3
    agent = [c for c in llm.calls if c["kind"] == "complete" and c["tools"]]
    assert agent[0]["system"].startswith("You are AfterCare's diet agent")
    # The server asked its own fixed question, not the words in the request.
    assert DIET_TOPIC_QUESTION in agent[0]["messages"][0]["content"]
    assert "anything at all" not in str(agent[0]["messages"])


def test_an_unknown_topic_is_rejected(client, confirmed_patient):
    assert ask_topic(client, confirmed_patient, topic="cooking").status_code == 422


@pytest.mark.parametrize("topic", [None, "diet"])
def test_the_ui_client_sends_the_topic_only_when_given(topic):
    from ui.api_client import BackendClient

    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.read().decode())
        return httpx.Response(200, json={"answer": "Hi.", "tier": 3, "outcome": "answered"})

    client = BackendClient("http://backend", transport=httpx.MockTransport(handler))
    asyncio.run(client.ask("t" * 43, "p1", "What foods?", topic=topic))

    assert ('"topic"' in seen[0]) == (topic is not None)
