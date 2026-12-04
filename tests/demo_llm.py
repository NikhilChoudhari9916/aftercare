"""Free demo extraction only; it cannot interpret a typed reminder time."""

from typing import Any

from app.llm import LLMUnavailable
from app.summary.reminder_time import TimeGuess
from tests.fakes import FakeLLM


class DemoLLM(FakeLLM):
    def extract(self, **kwargs: Any) -> Any:
        if kwargs.get("schema") is TimeGuess:
            raise LLMUnavailable("Typed reminder times are unavailable in the scripted demo")
        return super().extract(**kwargs)
