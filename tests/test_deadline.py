"""One deadline for every model call in a question (ADR-0058)."""

from typing import Any

import anthropic
import httpx2
import pytest

from app.deadline import DeadlineLLM
from app.llm import AnthropicLLM, LLMResponse, LLMUnavailable
from tests.test_llm import ASK, Reading, message, text


class Recording:
    """A pretend model that notes what it was asked and never takes time."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def complete(self, **kwargs: Any) -> LLMResponse:
        self.calls.append(kwargs)
        return LLMResponse(text="ok", tool_calls=[], stop_reason="end_turn", content=[])

    def extract(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        return Reading(name="x", count=1)


class Clock:
    def __init__(self, now: float = 100.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def test_every_call_gets_only_the_time_that_is_left():
    inner, clock = Recording(), Clock(100.0)
    llm = DeadlineLLM(inner, deadline=140.0, clock=clock)

    llm.complete(model="m", system="s", messages=[])
    clock.now = 125.0
    llm.extract(model="m", system="s", user="u", schema=Reading)

    assert [call["timeout_s"] for call in inner.calls] == [40.0, 15.0]


def test_no_new_call_starts_once_the_deadline_has_passed():
    inner, clock = Recording(), Clock(100.0)
    llm = DeadlineLLM(inner, deadline=140.0, clock=clock)
    clock.now = 140.5

    with pytest.raises(LLMUnavailable):
        llm.complete(model="m", system="s", messages=[])
    with pytest.raises(LLMUnavailable):
        llm.extract(model="m", system="s", user="u", schema=Reading)

    assert inner.calls == []


def test_a_call_exactly_at_the_deadline_does_not_start():
    inner, clock = Recording(), Clock(140.0)

    with pytest.raises(LLMUnavailable):
        DeadlineLLM(inner, deadline=140.0, clock=clock).complete(model="m", system="s", messages=[])

    assert inner.calls == []


# --- the real wrapper honours the limit and does not retry ---


def attempts_with(timeout_s: float | None) -> tuple[int, list[float]]:
    attempts: list[float] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        attempts.append(request.extensions["timeout"]["read"])
        return httpx2.Response(500, json={"type": "error", "error": {"type": "api_error"}})

    client = anthropic.Anthropic(
        api_key="test-key",
        max_retries=2,
        http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handler)),
    )
    with pytest.raises(LLMUnavailable):
        AnthropicLLM("test-key", 60.0, client=client).complete(**ASK, timeout_s=timeout_s)
    return len(attempts), attempts


def test_without_a_limit_a_failing_call_is_retried_as_before():
    count, _ = attempts_with(None)

    assert count == 3  # the first try and two retries


def test_with_a_limit_there_is_one_attempt_that_ends_by_then():
    count, timeouts = attempts_with(2.5)

    assert count == 1
    assert timeouts == [2.5]


def test_a_limit_does_not_change_what_a_good_call_returns():
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, json=message([text("Hi.")]))

    client = anthropic.Anthropic(
        api_key="test-key",
        max_retries=2,
        http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handler)),
    )

    reply = AnthropicLLM("test-key", 60.0, client=client).complete(**ASK, timeout_s=5.0)

    assert reply.text == "Hi."
