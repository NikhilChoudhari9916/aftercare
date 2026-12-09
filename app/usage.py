"""Records what each model call used, tied to a patient and a purpose (ADR-0055).

Counts, model, purpose and time only. Never a question, an answer or a document: a usage row,
like a QALog row, holds no patient text (ADR-0031). Nothing here limits or blocks a call yet; it
only measures, so the limits can be set from real numbers.
"""

import logging
import threading
from typing import Any, TypeVar

from pydantic import BaseModel
from sqlalchemy.engine import Engine
from sqlmodel import Session

from app.config import LONG_PROMPT_PRICES, LONG_PROMPT_TOKENS, MODEL_PRICES
from app.llm import LLM, LLMResponse, OnUsage, Usage
from app.models import LLMUsage

logger = logging.getLogger(__name__)

# The safety classifier's three calls finish on three threads at about the same time. One write at
# a time keeps SQLite from refusing one of them (a refused write is dropped, not retried).
_WRITE_LOCK = threading.Lock()

T = TypeVar("T", bound=BaseModel)

# The structured replies each part of the app asks for, by the name of their shape.
_PURPOSE_BY_SCHEMA = {
    "ExtractionResult": "upload_extract",
    "Route": "router",
    "GroundingVerdict": "support_check",
    "TimeGuess": "reminder_time",
}


def estimate_cost_micro_usd(model: str, usage: Usage) -> int | None:
    """Millionths of a dollar (a price per million tokens is exactly that per token)."""
    prices = MODEL_PRICES.get(model)
    if prices is None:
        return None
    if usage.input_tokens > LONG_PROMPT_TOKENS and model in LONG_PROMPT_PRICES:
        prices = LONG_PROMPT_PRICES[model]
    return round(usage.input_tokens * prices[0] + usage.output_tokens * prices[1])


def purpose_of(*, schema: type | None, tools: Any) -> str:
    """Why a call was made, from its shape. A call with tools is the answering agent; a plain
    one is the safety classifier. Anything unrecognised is "other", so it is still counted."""
    if schema is not None:
        return _PURPOSE_BY_SCHEMA.get(schema.__name__, "other")
    return "agent" if tools else "safety_classifier"


class UsageRecorder:
    """Writes one LLMUsage row per call, in its own short database session."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def record(
        self, *, patient_id: str, user_id: str | None, purpose: str, model: str, usage: Usage
    ) -> None:
        row = LLMUsage(
            patient_id=patient_id,
            user_id=user_id,
            purpose=purpose,
            model=model,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            cost_micro_usd=estimate_cost_micro_usd(model, usage),
            duration_ms=usage.duration_ms,
        )
        try:
            with _WRITE_LOCK, Session(self._engine) as db:
                db.add(row)
                db.commit()
        except Exception as error:  # noqa: BLE001  (bookkeeping must never fail an answer)
            # The type only. IDs and counts are not worth a crash on the safety path.
            logger.warning("could not record model usage: %s", type(error).__name__)


class MeteredLLM:
    """Wraps a model so each call is counted for one patient. Not a limit: it only measures.

    The patient and user are held here, not in a global, because the safety classifier runs its
    three calls on separate threads.
    """

    def __init__(
        self, inner: LLM, recorder: UsageRecorder, *, patient_id: str, user_id: str | None
    ) -> None:
        self._inner = inner
        self._recorder = recorder
        self._patient_id = patient_id
        self._user_id = user_id

    def _sink(self, model: str, purpose: str, outer: OnUsage | None = None) -> OnUsage:
        def on_usage(usage: Usage) -> None:
            if outer is not None:
                outer(usage)  # a trace step's token counts (ADR-0064)
            self._recorder.record(
                patient_id=self._patient_id,
                user_id=self._user_id,
                purpose=purpose,
                model=model,
                usage=usage,
            )

        return on_usage

    def complete(self, *, on_usage: OnUsage | None = None, **kwargs: Any) -> LLMResponse:
        purpose = purpose_of(schema=None, tools=kwargs.get("tools"))
        sink = self._sink(kwargs["model"], purpose, on_usage)
        return self._inner.complete(**kwargs, on_usage=sink)

    def extract(self, *, on_usage: OnUsage | None = None, **kwargs: Any) -> Any:
        purpose = purpose_of(schema=kwargs.get("schema"), tools=None)
        return self._inner.extract(
            **kwargs, on_usage=self._sink(kwargs["model"], purpose, on_usage)
        )
