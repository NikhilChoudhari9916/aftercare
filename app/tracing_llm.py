"""A model wrapper that records each call as one trace step (ADR-0064).

It is handed its buffer, not reading the request's context variable, because the safety classifier
makes its three calls on its own threads, where that variable is not set.
"""

from typing import Any

from app.llm import LLM, LLMResponse, OnUsage, Usage
from app.tracing import StepRecord, TraceBuffer, trace_step
from app.usage import purpose_of


def _chain(record: StepRecord, outer: OnUsage | None) -> OnUsage:
    def on_usage(usage: Usage) -> None:
        record.input_tokens = usage.input_tokens
        record.output_tokens = usage.output_tokens
        if outer is not None:
            outer(usage)

    return on_usage


class TracingLLM:
    def __init__(self, inner: LLM, buffer: TraceBuffer) -> None:
        self._inner = inner
        self._buffer = buffer

    def complete(self, **kwargs: Any) -> LLMResponse:
        purpose = purpose_of(schema=None, tools=kwargs.get("tools"))
        with trace_step(f"model:{purpose}", buffer=self._buffer) as record:
            kwargs["on_usage"] = _chain(record, kwargs.get("on_usage"))
            return self._inner.complete(**kwargs)

    def extract(self, **kwargs: Any) -> Any:
        purpose = purpose_of(schema=kwargs.get("schema"), tools=None)
        with trace_step(f"model:{purpose}", buffer=self._buffer) as record:
            kwargs["on_usage"] = _chain(record, kwargs.get("on_usage"))
            return self._inner.extract(**kwargs)
