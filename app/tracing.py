"""Step traces for every request: names, statuses, times and error categories (ADR-0064).

A request's steps are collected in a `TraceBuffer` and written in one commit when it ends, by a
separate database session, so a rollback in the route cannot lose them. Nothing here stores text:
an exception is reduced to a fixed category, because its message can echo patient words
(ADR-0031). Recording must never fail a request, so every write error is logged by type only.
"""

import functools
import logging
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Literal, TypeVar

from sqlalchemy.engine import Engine
from sqlmodel import Session

from app.config import get_settings
from app.llm import LLMError, LLMUnavailable
from app.models import Patient, RequestTrace, TraceStep

# The same lock as the model-usage rows: requests finishing on several threads at once must write
# one at a time, or SQLite refuses one and that trace is lost.
from app.usage import _WRITE_LOCK as BOOKKEEPING_WRITE_LOCK  # noqa: E402

logger = logging.getLogger(__name__)

ErrorCategory = Literal[
    "timeout",
    "deadline",
    "model_error",
    "tool_error",
    "validation_failed",
    "busy",
    "access_denied",
    "not_found",
    "bad_input",
    "internal_error",
]
StepStatus = Literal["ok", "fallback", "retry", "error", "skipped"]


@dataclass
class StepRecord:
    step: str
    status: StepStatus = "ok"
    ms: int = 0
    error_category: ErrorCategory | None = None
    attempt: int = 1
    input_tokens: int | None = None
    output_tokens: int | None = None


class TraceBuffer:
    """The steps of one request. Thread-safe: the safety classifier records from its own threads."""

    def __init__(self, request_id: str) -> None:
        self.request_id = request_id
        self.patient_id: str | None = None
        self.user_id: str | None = None
        self.workflow = "other"
        self.route = "unmatched"
        self.method = ""
        self.outcome: str | None = None
        self.error_category: ErrorCategory | None = None
        # Set after the patient's data was deleted, so this request's own row does not
        # re-create a record tied to them (ADR-0062).
        self.forget_patient = False
        self._lock = threading.Lock()
        self._steps: list[tuple[int, StepRecord]] = []
        self._next_seq = 1

    def reserve(self) -> int:
        """The next step number, taken when a step starts, so a step is numbered before the
        steps it contains (a model call inside its agent node)."""
        with self._lock:
            seq = self._next_seq
            self._next_seq += 1
            return seq

    def add(self, record: StepRecord, seq: int | None = None) -> None:
        if seq is None:
            seq = self.reserve()
        with self._lock:
            self._steps.append((seq, record))

    def steps(self) -> list[tuple[int, StepRecord]]:
        with self._lock:
            return sorted(self._steps, key=lambda pair: pair[0])

    def take_steps(self) -> list[tuple[int, StepRecord]]:
        """Return the steps and clear them, for a background job's own write. Seq keeps counting."""
        with self._lock:
            taken, self._steps = self._steps, []
            return taken


current_trace: ContextVar[TraceBuffer | None] = ContextVar("current_trace", default=None)


def get_trace() -> TraceBuffer | None:
    return current_trace.get()


def category_for_status(status: int) -> ErrorCategory | None:
    """The category of an HTTP status the app answered with; None for a success."""
    if status in (401, 403):
        return "access_denied"
    if status == 404:
        return "not_found"
    if 400 <= status < 500:
        return "bad_input"
    if status >= 500:
        return "internal_error"
    return None


def error_category(error: BaseException) -> ErrorCategory:
    """A fixed category for an exception. Never its message, which can hold patient text."""
    from app.deadline import DeadlinePassed  # here, so the deadline module stays independent

    status = getattr(error, "status_code", None)
    if isinstance(status, int):  # a refusal the route raised on purpose (HTTPException)
        return category_for_status(status) or "internal_error"
    if isinstance(error, DeadlinePassed):
        return "deadline"
    if isinstance(error, TimeoutError) or (
        isinstance(error, LLMUnavailable) and str(error).startswith("APITimeoutError")
    ):
        return "timeout"
    if isinstance(error, LLMError):
        return "model_error"
    return "internal_error"


@contextmanager
def trace_step(
    step: str, *, buffer: TraceBuffer | None = None, attempt: int = 1
) -> Iterator[StepRecord]:
    """Time a block as one step. The caller may set the yielded record's status or counts."""
    target = buffer if buffer is not None else get_trace()
    seq = target.reserve() if target is not None else None
    record = StepRecord(step=step, attempt=attempt)
    started = time.monotonic()
    try:
        yield record
    except BaseException as error:
        record.status = "error"
        record.error_category = error_category(error)
        raise
    finally:
        record.ms = int((time.monotonic() - started) * 1000)
        if target is not None:
            target.add(record, seq)


S = TypeVar("S")


def traced_node(
    name: str,
    node: Callable[[S], dict[str, Any]],
    *,
    prefix: str = "",
    buffer: TraceBuffer | None = None,
) -> Callable[[S], dict[str, Any]]:
    """Wrap a graph node so each run is one step, named after the node."""

    def run(state: S) -> dict[str, Any]:
        attempt = 1
        if isinstance(state, dict):
            attempt = (state.get("attempts") or 0) + 1
        with trace_step(prefix + name, buffer=buffer, attempt=attempt) as record:
            update = node(state)
            if name == "fallback" or update.get("outcome") == "fallback":
                record.status = "fallback"
            elif name == "retry":
                record.status = "retry"
            validation = update.get("validation")
            if validation is not None and not validation.passed:
                record.error_category = "validation_failed"
            return update

    return run


F = TypeVar("F", bound=Callable[..., Any])


def traced_route(name: str) -> Callable[[F], F]:
    """Record a whole route body as one step called `name`. For the pages built by code alone,
    which have no graph nodes or model calls of their own to trace (ADR-0064)."""

    def decorate(route: F) -> F:
        @functools.wraps(route)
        def run(*args: Any, **kwargs: Any) -> Any:
            with trace_step(name):
                return route(*args, **kwargs)

        return run  # type: ignore[return-value]

    return decorate


def flush(
    engine: Engine,
    buffer: TraceBuffer,
    *,
    http_status: int | None,
    total_ms: int | None,
    write_request: bool,
) -> None:
    """Write the buffer's steps (and the request row) in one commit. Never raises."""
    try:
        if not get_settings().tracing_enabled:
            return
        if buffer.forget_patient:
            buffer.patient_id = None
        rows: list = []
        if write_request:
            rows.append(
                RequestTrace(
                    id=buffer.request_id,
                    workflow=buffer.workflow,
                    route=buffer.route,
                    method=buffer.method,
                    patient_id=buffer.patient_id,
                    user_id=buffer.user_id,
                    http_status=http_status,
                    outcome=buffer.outcome,
                    error_category=buffer.error_category,
                    total_ms=total_ms,
                )
            )
        rows.extend(
            TraceStep(
                request_id=buffer.request_id,
                patient_id=buffer.patient_id,
                seq=seq,
                step=record.step,
                status=record.status,
                error_category=record.error_category,
                attempt=record.attempt,
                ms=record.ms,
                input_tokens=record.input_tokens,
                output_tokens=record.output_tokens,
            )
            for seq, record in buffer.take_steps()
        )
        with BOOKKEEPING_WRITE_LOCK, Session(engine) as db:
            if buffer.patient_id is not None and db.get(Patient, buffer.patient_id) is None:
                # Deleted while this request or its job was still running: tie nothing to them,
                # so the rows fall under the 30-day purge instead of outliving the patient.
                for row in rows:
                    row.patient_id = None
            db.add_all(rows)
            db.commit()
    except Exception as error:  # noqa: BLE001  (a trace must never fail the request)
        logger.warning("could not write the request trace: %s", type(error).__name__)


# Route templates to workflow names (ADR-0064). Anything not listed is "other".
WORKFLOW_BY_ROUTE: dict[str, str] = {
    "/patients/{patient_id}/ask": "ask",
    "/documents": "upload",
    "/patients/{patient_id}/profile": "profile",
    "/patients/{patient_id}/summary": "summary",
    "/patients/{patient_id}/schedule": "schedule",
    "/patients/{patient_id}/plan": "plan",
    "/patients/{patient_id}/schedule.ics": "calendar",
    "/patients/{patient_id}/reminder-time": "reminder_time",
    "/patients/{patient_id}/visit-prep": "visit_prep",
}
_MEMORY_ROUTES = ("/memory", "/symptoms", "/doses", "/questions")


def workflow_for(route: str) -> str:
    if route in WORKFLOW_BY_ROUTE:
        return WORKFLOW_BY_ROUTE[route]
    if route.startswith("/patients/{patient_id}") and any(part in route for part in _MEMORY_ROUTES):
        return "memory"
    return "other"
