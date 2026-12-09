"""Free scripted models for the demo backend and the load test: no key and no cost."""

import json
import time
from typing import Any

from app.agents.question_graph import Route
from app.llm import LLMResponse, LLMUnavailable, ToolCall
from app.qa.grounding import GroundingVerdict
from app.summary.reminder_time import TimeGuess
from tests.fakes import FakeLLM


class DemoLLM(FakeLLM):
    """The upload model. It cannot interpret a typed reminder time."""

    def extract(self, **kwargs: Any) -> Any:
        if kwargs.get("schema") is TimeGuess:
            raise LLMUnavailable("Typed reminder times are unavailable in the scripted demo")
        return super().extract(**kwargs)


def _text(reply: str) -> LLMResponse:
    return LLMResponse(
        text=reply, tool_calls=[], stop_reason="end_turn", content=[{"type": "text", "text": reply}]
    )


def _passages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The passages the search tool returned earlier in this question."""
    found = []
    for message in messages:
        content = message.get("content")
        if not isinstance(content, list):
            continue
        for block in content:
            if isinstance(block, dict) and block.get("type") == "tool_result":
                data = json.loads(block["content"]).get("data") or {}
                found.extend(data.get("passages", []))
    return found


class DemoAskLLM:
    """The Ask model for the demo and the load test, for Patient 1's papers.

    It answers by the shape of each call, keeping nothing between calls, so many questions can
    run at once on different threads. Each call first waits `delay_s`, standing in for the model
    service's response time. The safety classifier always reads Tier 3 and the router always picks
    a medicine question; the agent searches once, then cites a passage about furosemide.
    """

    def __init__(self, delay_s: float = 0.5) -> None:
        self.delay_s = delay_s

    def _wait(self) -> None:
        if self.delay_s > 0:
            time.sleep(self.delay_s)

    def complete(self, *, messages, tools=None, on_usage=None, **_kwargs: Any) -> LLMResponse:
        self._wait()
        FakeLLM()._report(on_usage)
        if not tools:
            return _text("TIER 3")
        passages = _passages(messages)
        if not passages:
            arguments = {"query": "furosemide"}
            block = {
                "type": "tool_use",
                "id": "demo-1",
                "name": "search_patient_document",
                "input": arguments,
            }
            call = ToolCall(id="demo-1", name="search_patient_document", input=arguments)
            return LLMResponse(text="", tool_calls=[call], stop_reason="tool_use", content=[block])
        cited = next(
            (p for p in passages if "furosemide" in p.get("text", "").casefold()), passages[0]
        )
        return _text(
            "<analysis>checked</analysis>\n"
            "Your discharge papers say to take "
            f"**furosemide, 40 mg, once a day in the morning**. [{cited['id']}]\n"
            "<followups>\n- What changed?\n</followups>"
        )

    def extract(self, *, schema, user="", on_usage=None, **kwargs: Any) -> Any:
        self._wait()
        if schema is Route:
            FakeLLM()._report(on_usage)
            return Route(
                route="MEDICINE",
                rewritten_question="What dose of furosemide is listed?",
                focus_medicine="furosemide",
            )
        if schema is GroundingVerdict:
            return FakeLLM().extract(schema=schema, user=user, on_usage=on_usage, **kwargs)
        raise LLMUnavailable("The scripted demo model only answers Ask questions")
