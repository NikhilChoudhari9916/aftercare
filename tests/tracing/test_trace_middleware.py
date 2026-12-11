"""Every backend request gets an ID and one trace row (ADR-0064)."""

import re
import threading
from collections.abc import Callable

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.engine import Engine
from sqlmodel import Session, select

from app.db import make_engine
from app.models import RequestTrace, TraceStep
from app.tracing import trace_step, workflow_for
from tests.auth.helpers import FakeProvider
from tests.documents.test_upload_api import owner

HEX_ID = re.compile(r"^[0-9a-f]{32}$")
KEPT_ID = "0123456789abcdef0123456789abcdef"
REUSED_ID = "fedcba9876543210fedcba9876543210"


def traces(engine: Engine) -> list[RequestTrace]:
    with Session(engine) as db:
        return list(db.exec(select(RequestTrace)).all())


def trace_for(engine: Engine, request_id: str) -> RequestTrace:
    with Session(engine) as db:
        return db.get(RequestTrace, request_id)


def test_a_request_gets_a_new_id_when_none_is_sent(
    client: TestClient, confirmed_patient: str, engine: Engine
):
    response = client.get(f"/patients/{confirmed_patient}/summary")

    request_id = response.headers["X-Request-ID"]
    assert HEX_ID.match(request_id)
    row = trace_for(engine, request_id)
    assert row.workflow == "summary"
    assert row.route == "/patients/{patient_id}/summary"
    assert row.method == "GET"
    assert row.http_status == 200
    assert row.patient_id == confirmed_patient
    assert row.user_id is not None
    assert row.outcome == "ok"
    assert row.error_category is None
    assert row.total_ms >= 0


def test_only_a_standard_method_is_stored(
    client: TestClient, confirmed_patient: str, engine: Engine
):
    response = client.request("BREW", f"/patients/{confirmed_patient}/summary")

    assert trace_for(engine, response.headers["X-Request-ID"]).method == "OTHER"


def test_a_valid_incoming_id_is_kept(client: TestClient, confirmed_patient: str, engine: Engine):
    response = client.get(
        f"/patients/{confirmed_patient}/summary",
        headers={"X-Request-ID": KEPT_ID},
    )

    assert response.headers["X-Request-ID"] == KEPT_ID
    assert trace_for(engine, KEPT_ID) is not None


def test_an_invalid_incoming_id_is_replaced(
    client: TestClient, confirmed_patient: str, engine: Engine
):
    # Only the UI's own format (32 lowercase hex characters) is kept, so the ID cannot carry words.
    for bad in ("bad id with spaces", "a" * 65, "short", "my-chest-hurts-badly", "A" * 32):
        response = client.get(
            f"/patients/{confirmed_patient}/summary", headers={"X-Request-ID": bad}
        )
        assert HEX_ID.match(response.headers["X-Request-ID"])
        assert all(row.id != bad for row in traces(engine))


def test_a_reused_id_gets_a_new_one(client: TestClient, confirmed_patient: str, engine: Engine):
    url = f"/patients/{confirmed_patient}/summary"
    first = client.get(url, headers={"X-Request-ID": REUSED_ID}).headers["X-Request-ID"]
    second = client.get(url, headers={"X-Request-ID": REUSED_ID}).headers["X-Request-ID"]

    assert first == REUSED_ID
    assert second != first
    assert trace_for(engine, second) is not None


def test_health_is_not_traced(client: TestClient, engine: Engine):
    response = client.get("/health")

    assert "X-Request-ID" not in response.headers
    assert traces(engine) == []


def test_status_codes_map_to_categories(
    client: TestClient,
    new_client: Callable[[], TestClient],
    provider: FakeProvider,
    confirmed_patient: str,
    engine: Engine,
):
    signed_out = new_client()
    unauthorised = signed_out.get(f"/patients/{confirmed_patient}/summary")
    stranger = new_client()
    owner(stranger, provider, sub="stranger", email="s@example.com")
    probed = stranger.get(f"/patients/{confirmed_patient}/summary")

    assert unauthorised.status_code == 401
    assert trace_for(engine, unauthorised.headers["X-Request-ID"]).error_category == "access_denied"
    assert probed.status_code == 404
    row = trace_for(engine, probed.headers["X-Request-ID"])
    assert (row.error_category, row.outcome) == ("not_found", "error")


def test_routes_map_to_workflow_names():
    assert workflow_for("/patients/{patient_id}/ask") == "ask"
    assert workflow_for("/documents") == "upload"
    assert workflow_for("/patients/{patient_id}/profile") == "profile"
    assert workflow_for("/patients/{patient_id}/schedule.ics") == "calendar"
    assert workflow_for("/patients/{patient_id}/memory/{entry_id}") == "memory"
    assert workflow_for("/patients/{patient_id}/doses") == "memory"
    assert workflow_for("/me") == "other"


def test_simultaneous_requests_do_not_mix_steps(app: FastAPI, engine: Engine):
    @app.get("/test-only/step/{name}")
    def record(name: str) -> dict[str, str]:
        with trace_step(f"step-{name}"):
            pass
        return {"ok": name}

    start = threading.Barrier(6, timeout=10)
    ids: dict[str, str] = {}

    def call(name: str) -> None:
        one = TestClient(app)  # no "with": the app's startup work is not needed here
        start.wait()
        ids[name] = one.get(f"/test-only/step/{name}").headers["X-Request-ID"]

    threads = [threading.Thread(target=call, args=(str(n),)) for n in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert len(ids) == 6
    with Session(engine) as db:
        for name, request_id in ids.items():
            steps = db.exec(select(TraceStep).where(TraceStep.request_id == request_id)).all()
            assert [step.step for step in steps] == [f"step-{name}"]


def test_a_failed_trace_write_does_not_fail_the_request(
    app: FastAPI, client: TestClient, confirmed_patient: str
):
    app.state.trace_engine = make_engine("sqlite://")  # no tables: every trace write fails

    assert client.get(f"/patients/{confirmed_patient}/summary").status_code == 200


def test_refused_requests_store_no_patient_id(
    new_client: Callable[[], TestClient],
    provider: FakeProvider,
    confirmed_patient: str,
    engine: Engine,
):
    # The patient ID comes only from a passed access check, never from the address the caller
    # typed, which could hold any words (ADR-0064: IDs only).
    signed_out = new_client().get(f"/patients/{confirmed_patient}/summary")
    stranger = new_client()
    owner(stranger, provider, sub="stranger", email="s@example.com")
    probed = stranger.get(f"/patients/{confirmed_patient}/summary")
    typed = stranger.get("/patients/my chest hurts/summary")

    for response in (signed_out, probed, typed):
        assert response.status_code in (401, 404)
        assert trace_for(engine, response.headers["X-Request-ID"]).patient_id is None
