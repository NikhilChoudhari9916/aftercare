import json
from typing import Any, TypeVar

from pydantic import BaseModel

from app.extraction.schema import ExtractedProfile, ExtractionResult, from_profile
from app.llm import LLMResponse, LLMUnavailable, Usage

T = TypeVar("T", bound=BaseModel)


class FakeLLM:
    """A scripted stand-in for app.llm: no network, and every call is recorded."""

    def __init__(self, *, extractions: list | None = None, replies: list | None = None) -> None:
        self._extractions = list(extractions or [])
        self._replies = list(replies or [])
        self.calls: list[dict[str, Any]] = []
        self.grounding_reports: list[Any] = []

    def _report(self, on_usage) -> None:
        """Tell a metering wrapper the call used a fixed 100 input and 20 output tokens."""
        if on_usage is not None:
            on_usage(Usage(input_tokens=100, output_tokens=20, duration_ms=5))

    def queue_extraction(self, item) -> None:
        self._extractions.append(item)

    def queue_reply(self, item) -> None:
        self._replies.append(item)

    def extract(
        self,
        *,
        model,
        system,
        user,
        schema: type[T],
        max_tokens=8192,
        effort=None,
        on_usage=None,
        timeout_s=None,
        thinking=True,
    ) -> T:
        self._report(on_usage)
        self.calls.append(
            {
                "kind": "extract",
                "model": model,
                "system": system,
                "user": user,
                "schema": schema,
                "thinking": thinking,
                "max_tokens": max_tokens,
            }
        )
        if schema.__name__ == "GroundingVerdict":
            # This is an orchestration stub, not a semantic evaluator. Grounding tests queue
            # explicit supported/unsupported/malformed reports to exercise the actual guard.
            if self.grounding_reports:
                result = self.grounding_reports.pop(0)
                if isinstance(result, Exception):
                    raise result
                return result
            request = json.loads(user)
            passages = {
                **request["paper_passages"],
                **request.get("label_passages", {}),
                **request.get("schedule_passages", {}),
                **request.get("guidance_passages", {}),
            }
            return schema.model_validate(
                {
                    "claims": [
                        {
                            "claim_id": claim["id"],
                            "supported": True,
                            "evidence": [
                                {"source_id": cid, "quote": passages[cid]}
                                for cid in claim["source_ids"]
                            ],
                        }
                        for claim in request["claims"]
                    ]
                }
            )
        if (
            schema.__name__ == "Plan"
            and self._extractions
            and type(self._extractions[0]).__name__ != "Plan"
        ):
            # The orchestrator is on by default (ADR-0074), so the planner reads every question
            # first. A test that scripts only the router's reply gets the planner's documented
            # fallback, the router (ADR-0065); the queued reply (or error) is left for it.
            # Planner tests queue a Plan.
            raise LLMUnavailable("no plan scripted")
        item = self._extractions.pop(0)
        if isinstance(item, Exception):
            raise item
        if schema is ExtractionResult and isinstance(item, ExtractedProfile):
            return from_profile(item)  # tests write the profile they want; the model fills this
        return item

    def complete(
        self,
        *,
        model,
        system,
        messages,
        tools=None,
        max_tokens=4096,
        effort=None,
        on_usage=None,
        timeout_s=None,
    ) -> LLMResponse:
        self._report(on_usage)
        self.calls.append(
            {
                "kind": "complete",
                "model": model,
                "system": system,
                "messages": list(messages),
                "tools": tools,
                "effort": effort,
            }
        )
        item = self._replies.pop(0)
        if isinstance(item, Exception):
            raise item
        return item
