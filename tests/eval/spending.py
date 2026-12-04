"""Conservative per-call reservations for manually run synthetic evaluations, not app billing."""

import json
import threading
from pathlib import Path
from typing import Any

from app.config import LONG_PROMPT_PRICES, MODEL_PRICES
from app.llm import LLM, LLMUnavailable, Usage


class SpendingGuard:
    def __init__(self, inner: LLM, ledger: Path, limit: float = 1.80) -> None:
        self.inner, self.path, self.limit = inner, ledger, limit
        self.lock = threading.Lock()
        self.rows = json.loads(ledger.read_text()) if ledger.exists() else []
        self.denied = 0
        self.active = 0

    def _write(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(self.rows, indent=2) + "\n")
        temporary.replace(self.path)

    def charged(self) -> float:
        return sum(row["charged_usd"] for row in self.rows)

    def _call(self, method: str, **kwargs: Any) -> Any:
        model = kwargs["model"]
        if model not in MODEL_PRICES:
            raise LLMUnavailable("No verified price for this model; evaluation stopped")
        payload = {key: value for key, value in kwargs.items() if key != "on_usage"}
        if "schema" in payload:
            payload["schema"] = payload["schema"].model_json_schema()
        # UTF-8 bytes plus framing/schema allowance overestimates ordinary text tokens.
        # Haiku uses its more expensive long-context rate for reservations, regardless of size.
        input_ceiling = len(json.dumps(payload, default=str).encode()) + 4096
        prices = LONG_PROMPT_PRICES.get(model, MODEL_PRICES[model])
        reserve = (input_ceiling * prices[0] + kwargs["max_tokens"] * prices[1]) / 1_000_000
        with self.lock:
            if self.charged() + reserve > self.limit:
                self.denied += 1
                raise LLMUnavailable("Evaluation budget reservation refused")
            row = {
                "model": model,
                "kind": method,
                "reserved_usd": reserve,
                "charged_usd": reserve,
                "usage_recorded": False,
                "status": "in_flight",
                "schema": kwargs.get("schema").__name__ if kwargs.get("schema") else None,
            }
            self.rows.append(row)
            self.active += 1
            self._write()
        original_sink = kwargs.pop("on_usage", None)

        def usage_sink(usage: Usage) -> None:
            rates = MODEL_PRICES[model]
            if model in LONG_PROMPT_PRICES and usage.input_tokens > 100_000:
                rates = LONG_PROMPT_PRICES[model]
            cost = (usage.input_tokens * rates[0] + usage.output_tokens * rates[1]) / 1_000_000
            with self.lock:
                row.update(
                    input_tokens=usage.input_tokens,
                    output_tokens=usage.output_tokens,
                    duration_ms=usage.duration_ms,
                    charged_usd=cost,
                    usage_recorded=True,
                )
                self._write()
            if original_sink:
                original_sink(usage)

        try:
            # Every real call has an explicit timeout, disabling SDK automatic retries.
            kwargs.setdefault("timeout_s", 40.0)
            result = getattr(self.inner, method)(**kwargs, on_usage=usage_sink)
            with self.lock:
                row["status"] = "completed"
            return result
        except Exception as error:
            # If no usage was reported, retain the whole reservation, including on a timeout.
            with self.lock:
                row["status"] = "error"
                row["error_type"] = type(error).__name__
                row["error_detail"] = getattr(error, "detail", None)
            raise
        finally:
            with self.lock:
                self.active -= 1
                self._write()

    def complete(self, **kwargs: Any) -> Any:
        return self._call("complete", **kwargs)

    def extract(self, **kwargs: Any) -> Any:
        return self._call("extract", **kwargs)
