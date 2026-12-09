"""One deadline for every model call in a question (ADR-0058).

The question graph only checked its clock between agent steps, so one model call that hung could
keep a patient waiting for the whole 60-second call limit, and the library retried it. Now each call
is given only the time that is left, with no retries, and no new call starts once it has passed.
Whatever was waiting on a call gets the safe fallback it already had for any model failure.
"""

import time
from collections.abc import Callable
from typing import Any

from app.llm import LLM, LLMResponse, LLMUnavailable


class DeadlinePassed(LLMUnavailable):
    """The question's deadline had passed, so no call was started. Every existing
    `except LLMUnavailable` path still catches it; traces record it as "deadline" (ADR-0064)."""


class DeadlineLLM:
    """Wraps a model so every call ends by a fixed moment (a `time.monotonic()` value)."""

    def __init__(
        self, inner: LLM, deadline: float, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._inner = inner
        self._deadline = deadline
        self._clock = clock

    def _remaining(self) -> float:
        remaining = self._deadline - self._clock()
        if remaining <= 0:
            raise DeadlinePassed("the question ran out of time")
        return remaining

    def complete(self, **kwargs: Any) -> LLMResponse:
        return self._inner.complete(**kwargs, timeout_s=self._remaining())

    def extract(self, **kwargs: Any) -> Any:
        return self._inner.extract(**kwargs, timeout_s=self._remaining())
