"""Gives every backend request an ID and writes its trace when it ends (ADR-0064).

A plain ASGI middleware, so the request's `TraceBuffer` is set in the same context the route runs
in. The ID comes from the caller's X-Request-ID header when it has the UI's own format (32
lowercase hex characters) and was not used before; otherwise a new one is made. Anything else in
that header is ignored and never stored, so the header cannot carry text into the database.
"""

import re
import time
from uuid import uuid4

from sqlmodel import Session
from starlette.concurrency import run_in_threadpool
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.models import RequestTrace
from app.tracing import TraceBuffer, category_for_status, current_trace, flush, workflow_for

REQUEST_ID_HEADER = "X-Request-ID"
_SAFE_ID = re.compile(r"^[0-9a-f]{32}$")  # what uuid4().hex gives; it cannot carry words
_NOT_TRACED = {"/health"}


def valid_request_id(value: str | None) -> bool:
    return value is not None and bool(_SAFE_ID.match(value))


def _already_used(engine, request_id: str) -> bool:
    try:
        with Session(engine) as db:
            return db.get(RequestTrace, request_id) is not None
    except Exception:  # noqa: BLE001  (a trace must never fail the request: just use a new ID)
        return True


# The method the client sends is stored only when it is a standard one, so a made-up method
# cannot put arbitrary text in the trace table.
STANDARD_METHODS = frozenset({"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"})


def stored_method(method: str) -> str:
    return method if method in STANDARD_METHODS else "OTHER"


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
        buffer.method = stored_method(scope["method"])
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
            if buffer.error_category is None:
                buffer.error_category = category_for_status(status)
            if buffer.outcome is None:
                buffer.outcome = "error" if status >= 400 else "ok"
            total_ms = int((time.monotonic() - started) * 1000)
            await run_in_threadpool(
                flush, engine, buffer, http_status=status, total_ms=total_ms, write_request=True
            )
