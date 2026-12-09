"""Gives every backend request an ID and writes its trace when it ends (ADR-0064).

A plain ASGI middleware, so the request's `TraceBuffer` is set in the same context the route runs
in. The ID comes from the caller's X-Request-ID header when it is safe (letters, digits and
hyphens, 8 to 64 long) and not used before; otherwise a new one is made. Anything else in that
header is ignored and never stored, so the header cannot carry text into the database.
"""

import re
import time
from uuid import uuid4

from sqlmodel import Session
from starlette.concurrency import run_in_threadpool
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.models import RequestTrace
from app.tracing import ErrorCategory, TraceBuffer, current_trace, flush, workflow_for

REQUEST_ID_HEADER = "X-Request-ID"
_SAFE_ID = re.compile(r"^[A-Za-z0-9-]{8,64}$")
_NOT_TRACED = {"/health"}


def valid_request_id(value: str | None) -> bool:
    return value is not None and bool(_SAFE_ID.match(value))


def _category_for(status: int) -> ErrorCategory | None:
    if status in (401, 403):
        return "access_denied"
    if status == 404:
        return "not_found"
    if 400 <= status < 500:
        return "bad_input"
    if status >= 500:
        return "internal_error"
    return None


def _already_used(engine, request_id: str) -> bool:
    try:
        with Session(engine) as db:
            return db.get(RequestTrace, request_id) is not None
    except Exception:  # noqa: BLE001  (a trace must never fail the request: just use a new ID)
        return True


class TraceMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"] in _NOT_TRACED:
            await self.app(scope, receive, send)
            return
        engine = scope["app"].state.trace_engine
        incoming = (
            dict(scope["headers"]).get(REQUEST_ID_HEADER.lower().encode(), b"").decode("latin-1")
        )
        request_id = incoming if valid_request_id(incoming) else None
        if request_id and await run_in_threadpool(_already_used, engine, request_id):
            request_id = None
        buffer = TraceBuffer(request_id or uuid4().hex)
        buffer.method = scope["method"]
        status = 500
        started = time.monotonic()

        async def send_with_id(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = list(message.get("headers", []))
                headers.append((REQUEST_ID_HEADER.lower().encode(), buffer.request_id.encode()))
                message = {**message, "headers": headers}
            await send(message)

        token = current_trace.set(buffer)
        try:
            await self.app(scope, receive, send_with_id)
        finally:
            current_trace.reset(token)
            route = scope.get("route")
            buffer.route = getattr(route, "path", "unmatched")
            buffer.workflow = workflow_for(buffer.route)
            if buffer.patient_id is None and not buffer.forget_patient:
                buffer.patient_id = scope.get("path_params", {}).get("patient_id")
            if buffer.error_category is None:
                buffer.error_category = _category_for(status)
            if buffer.outcome is None:
                buffer.outcome = "error" if status >= 400 else "ok"
            total_ms = int((time.monotonic() - started) * 1000)
            await run_in_threadpool(
                flush, engine, buffer, http_status=status, total_ms=total_ms, write_request=True
            )
