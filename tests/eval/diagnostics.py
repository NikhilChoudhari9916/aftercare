"""Visible drafts and structured verdicts for manual synthetic tests, never application logging."""

import json
from typing import Any

from app.llm import LLM
from app.qa.answer_text import parse_answer


class DiagnosticLLM:
    def __init__(self, inner: LLM) -> None:
        self.inner = inner
        self.events: list[dict[str, Any]] = []

    def complete(self, **kwargs: Any) -> Any:
        result = self.inner.complete(**kwargs)
        if kwargs.get("tools") and not result.tool_calls:
            # Only text a patient could see; never retain hidden analysis or reasoning blocks.
            self.events.append({"kind": "draft", "visible": parse_answer(result.text).visible})
        return result

    def extract(self, **kwargs: Any) -> Any:
        result = self.inner.extract(**kwargs)
        if kwargs["schema"].__name__ == "GroundingVerdict":
            self.events.append(
                {
                    "kind": "support",
                    "request": json.loads(kwargs["user"]),
                    "verdict": result.model_dump(mode="json"),
                }
            )
        return result
