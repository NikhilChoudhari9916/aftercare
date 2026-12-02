"""Two requests accepting the same invite at the same moment (ADR-0060, review finding).

The first test runs two real threads against a file database and holds both after they have read
the invite as still open, so the overlap is certain, not a matter of luck. The second one makes the
database refuse the access row, which is the backstop if some other path ever gets there first.
"""

import threading
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app.auth import invites as invites_module
from app.db import init_db, make_engine
from app.models import (
    AccessEvent,
    AccessEventKind,
    AccessStatus,
    Invite,
    InviteStatus,
    PatientAccess,
    Role,
)
from tests.auth.helpers import FakeProvider, sign_in

AIDE_EMAIL = "aide@example.com"


@pytest.fixture
def engine(tmp_path: Path) -> Engine:
    """A real file, because threads need separate connections to be a real race."""
    engine = make_engine(f"sqlite:///{tmp_path / 'race.db'}")
    init_db(engine)
    return engine


@pytest.fixture
def open_invite(
    app: FastAPI, provider: FakeProvider, new_client: Callable[[], TestClient]
) -> Iterator[tuple[TestClient, str, str]]:
    """(the aide's browser, the patient id, the invite id), signed in, invite waiting."""
    owner = new_client()
    sign_in(owner, provider, sub="owner-sub", email="owner@example.com", name="Olivia Owner")
    patient_id = owner.get("/me").json()["patients"][0]["id"]
    invite_id = owner.post(f"/patients/{patient_id}/invites", json={"email": AIDE_EMAIL}).json()[
        "id"
    ]
    aide = TestClient(app, follow_redirects=False, raise_server_exceptions=False)
    sign_in(aide, provider, sub="aide-sub", email=AIDE_EMAIL, name="Alan Aide")
    yield aide, patient_id, invite_id


def _rows(engine: Engine, patient_id: str):
    with Session(engine) as db:
        access = db.exec(
            select(PatientAccess).where(
                PatientAccess.patient_id == patient_id, PatientAccess.role == Role.AIDE
            )
        ).all()
        invites = db.exec(select(Invite).where(Invite.patient_id == patient_id)).all()
        events = db.exec(
            select(AccessEvent).where(
                AccessEvent.patient_id == patient_id,
                AccessEvent.kind == AccessEventKind.INVITE_ACCEPTED,
            )
        ).all()
    return access, invites, events


def test_two_accepts_at_the_same_moment_give_one_access_row_and_no_500(
    open_invite, engine: Engine, monkeypatch: pytest.MonkeyPatch
):
    aide, patient_id, invite_id = open_invite
    both_have_read_the_invite = threading.Barrier(2, timeout=10)
    real_normalize = invites_module._normalize

    def normalize_after_both_have_read(email: str) -> str:
        # The accept route calls this right after it found the invite open, and before it writes.
        both_have_read_the_invite.wait()
        return real_normalize(email)

    monkeypatch.setattr(invites_module, "_normalize", normalize_after_both_have_read)
    results: list[tuple[int, dict]] = []

    def accept() -> None:
        response = aide.post(f"/invites/{invite_id}/accept")
        is_json = response.headers.get("content-type", "").startswith("application/json")
        results.append((response.status_code, response.json() if is_json else {}))

    threads = [threading.Thread(target=accept) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert len(results) == 2
    codes = sorted(code for code, _ in results)
    assert codes == [200, 409], results  # one wins, the other is told plainly; never a 500
    loser = next(body for code, body in results if code == 409)
    assert "invitation" in loser["detail"].lower()
    access, invites, events = _rows(engine, patient_id)
    assert [(a.status, a.role) for a in access] == [(AccessStatus.ACTIVE, Role.AIDE)]
    assert [i.status for i in invites] == [InviteStatus.ACCEPTED]
    assert len(events) == 1  # accepted exactly once


def test_if_the_database_refuses_the_access_row_the_aide_gets_a_409_not_a_500(
    open_invite, engine: Engine, monkeypatch: pytest.MonkeyPatch
):
    aide, patient_id, invite_id = open_invite
    real_commit = Session.commit

    def refuse_once(self: Session) -> None:
        if any(isinstance(obj, PatientAccess) for obj in self.new):
            monkeypatch.setattr(Session, "commit", real_commit)
            raise IntegrityError("INSERT INTO patientaccess", {}, Exception("UNIQUE failed"))
        real_commit(self)

    monkeypatch.setattr(Session, "commit", refuse_once)

    response = aide.post(f"/invites/{invite_id}/accept")

    assert response.status_code == 409
    assert "invitation" in response.json()["detail"].lower()
    access, invites, _ = _rows(engine, patient_id)
    assert access == []  # nothing half-done
    assert [i.status for i in invites] == [InviteStatus.PENDING]
