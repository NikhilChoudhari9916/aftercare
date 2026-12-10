"""A scripted model for the orchestrator tests. Parts run on separate threads, so the order of
calls is not fixed: each agent reply is picked by a key found in the agent's prompt instead."""

import threading
from typing import Any

from app.agents.plan import Plan
from app.agents.question_graph import Route
from tests.fakes import FakeLLM


class KeyedLLM(FakeLLM):
    def __init__(
        self,
        *,
        plan: Plan | Exception | None = None,
        routes: list[Route | Exception] | None = None,
        replies: dict[str, list[Any]] | None = None,
    ) -> None:
        super().__init__()
        self._plan = plan
        self._routes = list(routes or [])
        self._keyed = {key: list(items) for key, items in (replies or {}).items()}
        self._lock = threading.Lock()

    def extract(self, *, schema, **kwargs):
        if schema is Plan:
            with self._lock:
                self.calls.append({"kind": "extract", "schema": schema, **kwargs})
            if self._plan is None or isinstance(self._plan, Exception):
                raise self._plan or AssertionError("no plan was scripted")
            return self._plan
        if schema is Route:
            with self._lock:
                self.calls.append({"kind": "extract", "schema": schema, **kwargs})
                item = self._routes.pop(0)
            if isinstance(item, Exception):
                raise item
            return item
        with self._lock:
            return super().extract(schema=schema, **kwargs)

    def complete(self, *, system, messages, **kwargs):
        with self._lock:
            self.calls.append({"kind": "complete", "system": system, "messages": list(messages)})
            key = next((k for k in self._keyed if k in system), None)
            if key is None:
                raise AssertionError("no scripted reply matches this agent prompt")
            item = self._keyed[key].pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def planner_calls(self) -> list[dict]:
        return [c for c in self.calls if c.get("schema") is Plan]

    def agent_prompts(self) -> list[str]:
        return [c["system"] for c in self.calls if c["kind"] == "complete"]
