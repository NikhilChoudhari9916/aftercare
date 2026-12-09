"""`DELETE /patients/{id}`: the patient's own "delete my data" (ADR-0062)."""

import logging
from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

import app.jobs.cleanup as cleanup
from app.config import Settings
from app.memory.session import get_session_memory
from app.models import AccessEvent, AccessEventKind, Patient, User
from app.storage import patient_dir
from tests.auth.helpers import FakeProvider, sign_in
from tests.jobs.helpers import AIDE_EMAIL, SECRET_TEXT, populate_existing, rows_of

OWNER_EMAIL = "olivia@example.com"
REAL_AIDE_EMAIL = "real.aide@example.com"


@pytest.fixture(autouse=True)
def _clean_memory():
    memory = get_session_memory()
    yield
    for key in [k for k in memory._items]:
        del memory._items[key]


def _sign_in(client: TestClient, provider: FakeProvider, sub: str, email: str, name: str) -> str:
    sign_in(client, provider, sub=sub, email=email, name=name)
    return client.get("/me").json()["patients"][0]["id"]


@pytest.fixture
def owner(client: TestClient, provider: FakeProvider, db: Session, settings: Settings):
    """The patient, signed in, with a full set of data, an invited aide and a conversation."""
    patient_id = _sign_in(client, provider, "owner-sub", OWNER_EMAIL, "Olivia Owner")
    populate_existing(db, settings.storage_dir, get_session_memory(), patient_id, "olivia")
    return client, patient_id


@pytest.fixture
def aide(new_client: Callable[[], TestClient], provider: FakeProvider, owner):
    """An aide who has accepted the owner's invitation."""
    client, patient_id = owner
    person = new_client()
    _sign_in(person, provider, "aide-sub", REAL_AIDE_EMAIL, "Alan Aide")
    invite_id = client.post(
        f"/patients/{patient_id}/invites", json={"email": REAL_AIDE_EMAIL}
    ).json()["id"]
    assert person.post(f"/invites/{invite_id}/accept").status_code == 200
    return person


def _without_access_log(rows: dict[str, list[str]]) -> dict[str, list[str]]:
    return {table: ids for table, ids in rows.items() if table != "accessevent"}


TRACE_TABLES = ("requesttrace", "tracestep")


def _nothing_deleted(before: dict[str, list[str]], after: dict[str, list[str]]) -> bool:
    """Every row is still there. The refused request itself adds trace rows (ADR-0064), which
    is not a deletion, so for those tables only the old rows must remain."""
    kept = all(set(before[table]) <= set(after[table]) for table in TRACE_TABLES)
    strip = lambda rows: {t: ids for t, ids in rows.items() if t not in TRACE_TABLES}  # noqa: E731
    return kept and strip(after) == strip(before)


def _helps(person: TestClient, patient_id: str) -> bool:
    return any(p["id"] == patient_id for p in person.get("/me").json()["patients"])


def test_the_owner_deletes_everything_with_confirm_and_gets_counts_only(
    owner, db: Session, settings: Settings
):
    client, patient_id = owner
    assert patient_dir(settings.storage_dir, patient_id).exists()

    response = client.delete(f"/patients/{patient_id}?confirm=true")

    assert response.status_code == 200
    body = response.json()
    assert body["patient_found"] and body["files_removed"] and body["file_error"] is None
    assert body["rows_deleted"]["patient"] == 1 and body["rows_deleted"]["document"] == 1
    assert SECRET_TEXT not in response.text and AIDE_EMAIL not in response.text
    assert all(not ids for ids in rows_of(db, patient_id).values())
    assert not patient_dir(settings.storage_dir, patient_id).exists()


def test_without_confirm_it_refuses_in_plain_words_and_deletes_nothing(
    owner, db: Session, settings: Settings
):
    client, patient_id = owner
    before = rows_of(db, patient_id)

    responses = [
        client.delete(f"/patients/{patient_id}"),
        client.delete(f"/patients/{patient_id}?confirm=false"),
        client.delete(f"/patients/{patient_id}?confirm=yes"),
        client.delete(f"/patients/{patient_id}?confirm="),
    ]

    for response in responses:
        assert response.status_code == 400
        assert "cannot be undone" in response.json()["detail"]
        assert "confirm=true" in response.json()["detail"]
    assert _nothing_deleted(before, rows_of(db, patient_id))
    assert patient_dir(settings.storage_dir, patient_id).exists()


def test_an_aide_gets_403_with_or_without_confirm_and_nothing_is_deleted(
    owner, aide, db: Session, settings: Settings
):
    _, patient_id = owner
    denied = select(AccessEvent).where(
        AccessEvent.kind == AccessEventKind.DENIED, AccessEvent.patient_id == patient_id
    )
    denied_before = len(db.exec(denied).all())
    before = rows_of(db, patient_id)

    assert aide.delete(f"/patients/{patient_id}").status_code == 403
    assert aide.delete(f"/patients/{patient_id}?confirm=true").status_code == 403

    # Only the two refused requests were recorded: the rest of the patient's data is as it was.
    assert _nothing_deleted(
        _without_access_log(before), _without_access_log(rows_of(db, patient_id))
    )
    assert patient_dir(settings.storage_dir, patient_id).exists()
    assert len(db.exec(denied).all()) == denied_before + 2


def test_someone_with_no_access_gets_the_same_404_as_for_a_patient_that_does_not_exist(
    owner, new_client: Callable[[], TestClient], provider: FakeProvider, db: Session
):
    _, patient_id = owner
    stranger = new_client()
    _sign_in(stranger, provider, "stranger-sub", "eve@example.com", "Eve")
    before = rows_of(db, patient_id)

    other = stranger.delete(f"/patients/{patient_id}?confirm=true")
    missing = stranger.delete("/patients/no-such-patient?confirm=true")

    assert (other.status_code, missing.status_code) == (404, 404)
    assert other.json() == missing.json()
    # A refused request is recorded in the access log (IDs only); nothing else changes.
    assert _nothing_deleted(
        _without_access_log(before), _without_access_log(rows_of(db, patient_id))
    )


def test_deleting_my_data_does_not_touch_another_owners_patient(
    owner,
    new_client: Callable[[], TestClient],
    provider: FakeProvider,
    db: Session,
    settings: Settings,
):
    client, patient_id = owner
    other_client = new_client()
    other_id = _sign_in(other_client, provider, "bob-sub", "bob@example.com", "Bob")
    populate_existing(db, settings.storage_dir, get_session_memory(), other_id, "bob")
    before = rows_of(db, other_id)

    assert client.delete(f"/patients/{patient_id}?confirm=true").status_code == 200

    assert _nothing_deleted(before, rows_of(db, other_id))
    assert patient_dir(settings.storage_dir, other_id).exists()
    assert other_client.delete(f"/patients/{patient_id}?confirm=true").status_code == 404


def test_not_signed_in_is_401(app, owner):
    _, patient_id = owner

    anonymous = TestClient(app, follow_redirects=False)

    assert anonymous.delete(f"/patients/{patient_id}?confirm=true").status_code == 401


def test_the_aides_access_ends_with_the_next_request(owner, aide):
    client, patient_id = owner
    assert _helps(aide, patient_id)
    assert aide.get(f"/patients/{patient_id}/schedule").status_code == 200

    assert client.delete(f"/patients/{patient_id}?confirm=true").status_code == 200

    assert not _helps(aide, patient_id)  # the same login cookie, no longer a way in
    assert aide.get(f"/patients/{patient_id}/schedule").status_code == 404
    assert aide.get("/me").status_code == 200  # their own sign-in still works


def test_the_owner_can_sign_in_and_upload_again_afterwards(owner, db: Session):
    client, patient_id = owner
    owner_user = db.exec(select(User).where(User.email == OWNER_EMAIL)).one()

    client.delete(f"/patients/{patient_id}?confirm=true")

    me = client.get("/me").json()
    assert me["user"]["email"] == OWNER_EMAIL
    assert [p["role"] for p in me["patients"]] == ["OWNER"]
    new_id = me["patients"][0]["id"]
    assert new_id != patient_id
    assert db.get(Patient, new_id).owner_user_id == owner_user.id
    assert client.get(f"/patients/{new_id}/extraction").status_code != 403


def test_a_second_delete_of_the_same_patient_is_a_plain_404(owner):
    client, patient_id = owner
    assert client.delete(f"/patients/{patient_id}?confirm=true").status_code == 200

    assert client.delete(f"/patients/{patient_id}?confirm=true").status_code == 404


def test_the_conversation_held_in_memory_is_dropped(owner):
    client, patient_id = owner
    memory = get_session_memory()
    assert any(key[1] == patient_id for key in memory._items)

    client.delete(f"/patients/{patient_id}?confirm=true")

    assert not any(key[1] == patient_id for key in memory._items)


def test_if_the_files_cannot_be_removed_the_answer_says_so_and_the_log_names_the_patient(
    owner, monkeypatch, caplog
):
    client, patient_id = owner

    def locked(*_args) -> None:
        raise PermissionError("in use")

    monkeypatch.setattr(cleanup, "delete_patient_files", locked)
    with caplog.at_level(logging.INFO):
        response = client.delete(f"/patients/{patient_id}?confirm=true")

    assert response.status_code == 200
    assert response.json()["files_removed"] is False
    assert response.json()["file_error"] == "PermissionError"
    assert patient_id in caplog.text


def test_the_logs_of_a_delete_hold_ids_and_counts_only(owner, caplog):
    client, patient_id = owner

    with caplog.at_level(logging.DEBUG):
        client.delete(f"/patients/{patient_id}?confirm=true")

    assert patient_id in caplog.text
    assert SECRET_TEXT not in caplog.text
    assert AIDE_EMAIL not in caplog.text
    assert REAL_AIDE_EMAIL not in caplog.text
    assert OWNER_EMAIL not in caplog.text
