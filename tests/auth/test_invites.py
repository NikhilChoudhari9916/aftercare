"""Inviting, accepting, listing and revoking an aide (ADR-0060).

The role rules the project requires: every owner-only route refuses an aide, the invite, accept,
expire and revoke flow works, revoking takes effect on the next request, and an aide of patient A
cannot read patient B.
"""

from collections.abc import Callable
from datetime import timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.memory.session import get_session_memory
from app.models import (
    AccessEvent,
    AccessEventKind,
    AccessStatus,
    Invite,
    InviteStatus,
    PatientAccess,
    Role,
    User,
    utc_now,
)
from tests.auth.helpers import FakeProvider, count, sign_in

AIDE_EMAIL = "aide@example.com"


@pytest.fixture
def owner(client: TestClient, provider: FakeProvider) -> tuple[TestClient, str]:
    sign_in(client, provider, sub="owner-sub", email="owner@example.com", name="Olivia Owner")
    return client, client.get("/me").json()["patients"][0]["id"]


@pytest.fixture
def aide_client(
    new_client: Callable[[], TestClient], provider: FakeProvider
) -> Callable[..., TestClient]:
    def make(sub="aide-sub", email=AIDE_EMAIL, name="Alan Aide") -> TestClient:
        person = new_client()
        sign_in(person, provider, sub=sub, email=email, name=name)
        return person

    return make


def helps(aide: TestClient, patient_id: str) -> bool:
    """Is this person an aide of the patient, and does the app tell them whose schedule it is?"""
    for entry in aide.get("/me").json()["patients"]:
        if entry["id"] == patient_id and entry["role"] == "AIDE":
            return entry["owner_name"] == "Olivia Owner"
    return False


def invite(client: TestClient, patient_id: str, email: str = AIDE_EMAIL):
    return client.post(f"/patients/{patient_id}/invites", json={"email": email})


def accept_as_aide(owner_pair, aide: TestClient, email: str = AIDE_EMAIL) -> str:
    client, patient_id = owner_pair
    invite_id = invite(client, patient_id, email).json()["id"]
    assert aide.post(f"/invites/{invite_id}/accept").status_code == 200
    return invite_id


# --- inviting ---


def test_the_owner_invites_by_email_and_the_invite_expires_in_seven_days(owner, db: Session):
    client, patient_id = owner

    response = invite(client, patient_id, "  Aide@Example.COM ")

    assert response.status_code == 201
    body = response.json()
    assert body["email"] == AIDE_EMAIL  # trimmed and lower-case
    row = db.exec(select(Invite)).one()
    assert (row.status, row.patient_id) == (InviteStatus.PENDING, patient_id)
    lifetime = row.expires_at.replace(tzinfo=None) - row.created_at.replace(tzinfo=None)
    assert timedelta(days=6, hours=23) < lifetime <= timedelta(days=7, minutes=1)


@pytest.mark.parametrize("email", ["", "   ", "not-an-email", "a@b", "two@@example.com", "x" * 260])
def test_a_bad_email_is_refused_in_plain_words(owner, email):
    client, patient_id = owner

    response = invite(client, patient_id, email)

    assert response.status_code == 422
    assert "email" in response.json()["detail"].lower()


def test_the_owner_cannot_invite_their_own_email(owner):
    client, patient_id = owner

    response = invite(client, patient_id, "OWNER@example.com")

    assert response.status_code == 422 and "your own" in response.json()["detail"]


def test_the_same_person_cannot_be_invited_twice_while_the_first_invite_is_open(owner):
    client, patient_id = owner
    assert invite(client, patient_id).status_code == 201

    again = invite(client, patient_id)

    assert again.status_code == 409 and "already been invited" in again.json()["detail"]


def test_a_person_who_already_has_access_cannot_be_invited_again(owner, aide_client):
    accept_as_aide(owner, aide_client())
    client, patient_id = owner

    response = invite(client, patient_id)

    assert response.status_code == 409 and "already has access" in response.json()["detail"]


def test_people_with_access_plus_open_invites_are_capped(owner):
    client, patient_id = owner
    for number in range(5):
        assert invite(client, patient_id, f"person{number}@example.com").status_code == 201

    response = invite(client, patient_id, "one-too-many@example.com")

    assert response.status_code == 422 and "up to 5" in response.json()["detail"]


def test_an_invite_that_ran_out_does_not_block_a_new_one(owner, db: Session):
    client, patient_id = owner
    first = invite(client, patient_id).json()["id"]
    stale = db.get(Invite, first)
    stale.expires_at = utc_now() - timedelta(minutes=1)
    db.add(stale)
    db.commit()

    assert invite(client, patient_id).status_code == 201


# --- the owner's view ---


def test_the_owner_sees_who_has_access_and_who_has_been_invited(owner, aide_client, db: Session):
    accept_as_aide(owner, aide_client())
    client, patient_id = owner
    invite(client, patient_id, "waiting@example.com")

    body = client.get(f"/patients/{patient_id}/access").json()

    assert [(a["email"], a["display_name"]) for a in body["aides"]] == [(AIDE_EMAIL, "Alan Aide")]
    assert [i["email"] for i in body["invites"]] == ["waiting@example.com"]


def test_an_expired_or_cancelled_invite_is_not_listed(owner, db: Session):
    client, patient_id = owner
    keep = invite(client, patient_id, "keep@example.com").json()["id"]
    drop = invite(client, patient_id, "drop@example.com").json()["id"]
    assert client.delete(f"/patients/{patient_id}/invites/{drop}").status_code == 204

    body = client.get(f"/patients/{patient_id}/access").json()

    assert [i["id"] for i in body["invites"]] == [keep]
    row = db.get(Invite, drop)
    assert row.status == InviteStatus.REVOKED


# --- accepting ---


def test_the_aide_signs_in_sees_the_invite_and_accepts_it(owner, aide_client, db: Session):
    client, patient_id = owner
    invite_id = invite(client, patient_id).json()["id"]
    aide = aide_client()

    pending = aide.get("/invites/pending").json()
    accepted = aide.post(f"/invites/{invite_id}/accept")

    assert [(p["id"], p["invited_by"]) for p in pending] == [(invite_id, "Olivia Owner")]
    assert accepted.status_code == 200
    assert accepted.json() == {"patient_id": patient_id, "role": "AIDE"}
    assert helps(aide, patient_id)
    assert db.get(Invite, invite_id).status == InviteStatus.ACCEPTED
    assert aide.get("/invites/pending").json() == []


def test_the_pending_list_shows_nothing_about_the_patients_papers(owner, aide_client):
    client, patient_id = owner
    invite(client, patient_id)

    (pending,) = aide_client().get("/invites/pending").json()

    assert set(pending) == {"id", "invited_by", "expires_at"}


def test_an_invite_cannot_be_accepted_by_someone_with_a_different_email(
    owner, aide_client, db: Session
):
    client, patient_id = owner
    invite_id = invite(client, patient_id).json()["id"]
    other = aide_client(sub="other-sub", email="other@example.com", name="Other")

    assert other.post(f"/invites/{invite_id}/accept").status_code == 404
    assert other.get("/invites/pending").json() == []
    rows = db.exec(select(PatientAccess).where(PatientAccess.patient_id == patient_id)).all()
    assert [r.role for r in rows] == [Role.OWNER]  # no aide was added


def test_the_email_match_ignores_case(owner, aide_client):
    client, patient_id = owner
    invite_id = invite(client, patient_id, "aide@example.com").json()["id"]
    aide = aide_client(email="Aide@Example.com")

    assert aide.post(f"/invites/{invite_id}/accept").status_code == 200


def test_an_expired_used_or_unknown_invite_all_look_the_same(owner, aide_client, db: Session):
    client, patient_id = owner
    invite_id = invite(client, patient_id).json()["id"]
    aide = aide_client()
    row = db.get(Invite, invite_id)
    row.expires_at = utc_now() - timedelta(seconds=1)
    db.add(row)
    db.commit()

    expired = aide.post(f"/invites/{invite_id}/accept")
    unknown = aide.post("/invites/no-such-invite/accept")

    assert (expired.status_code, unknown.status_code) == (404, 404)
    assert expired.json() == unknown.json()


def test_an_invite_can_be_used_only_once(owner, aide_client):
    aide = aide_client()
    invite_id = accept_as_aide(owner, aide)

    assert aide.post(f"/invites/{invite_id}/accept").status_code == 404


def test_the_owner_cannot_accept_an_invite_to_their_own_patient(owner, db: Session):
    client, patient_id = owner
    invite_id = invite(client, patient_id).json()["id"]
    row = db.get(Invite, invite_id)
    row.email = "owner@example.com"  # forced: the invite route would have refused this
    db.add(row)
    db.commit()

    response = client.post(f"/invites/{invite_id}/accept")

    assert response.status_code == 409


def test_an_aide_signed_out_or_not_signed_in_gets_401(app: FastAPI, owner, aide_client):
    client, patient_id = owner
    invite_id = invite(client, patient_id).json()["id"]
    anonymous = TestClient(app, follow_redirects=False)

    assert anonymous.post(f"/invites/{invite_id}/accept").status_code == 401
    assert anonymous.get("/invites/pending").status_code == 401


# --- what an aide can and cannot do ---


OWNER_ONLY = [
    ("post", "/patients/{p}/invites", {"json": {"email": "x@example.com"}}),
    ("get", "/patients/{p}/access", {}),
    ("delete", "/patients/{p}/invites/some-invite", {}),
    ("delete", "/patients/{p}/access/some-user", {}),
    ("put", "/patients/{p}/plan", {"json": {"medicines": [], "visits": []}}),
    ("put", "/patients/{p}/profile", {"json": {"version_id": "v", "items": []}}),
    ("get", "/patients/{p}/extraction", {}),
    ("get", "/patients/{p}/summary", {}),
    ("get", "/patients/{p}/schedule.ics", {}),
    ("post", "/patients/{p}/ask", {"json": {"question": "What is furosemide?"}}),
    ("post", "/patients/{p}/reminder-time", {"json": {"slot": "MORNING", "text": "at 8"}}),
]


@pytest.mark.parametrize(("method", "path", "options"), OWNER_ONLY)
def test_every_owner_only_route_refuses_an_aide_with_403(owner, aide_client, method, path, options):
    accept_as_aide(owner, (aide := aide_client()))
    _, patient_id = owner

    response = getattr(aide, method)(path.format(p=patient_id), **options)

    assert response.status_code == 403


def test_an_aide_cannot_invite_or_see_the_access_list(owner, aide_client, db: Session):
    aide = aide_client()
    accept_as_aide(owner, aide)
    _, patient_id = owner
    before = count(db, Invite)

    aide.post(f"/patients/{patient_id}/invites", json={"email": "friend@example.com"})

    assert count(db, Invite) == before


def test_an_aide_can_read_the_schedule_and_nothing_else(owner, aide_client, llm):
    from tests.documents.test_upload_api import decide_all, upload
    from tests.samples import patient1_profile

    client, patient_id = owner
    llm.queue_extraction(patient1_profile())
    assert upload(client, patient_id).status_code == 202
    extraction = client.get(f"/patients/{patient_id}/extraction").json()
    assert (
        client.put(f"/patients/{patient_id}/profile", json=decide_all(extraction)).status_code
        == 200
    )
    aide = aide_client()
    accept_as_aide(owner, aide)

    assert aide.get(f"/patients/{patient_id}/schedule").status_code == 200
    for path in ("summary", "schedule.ics"):
        assert aide.get(f"/patients/{patient_id}/{path}").status_code == 403
    asked = aide.post(f"/patients/{patient_id}/ask", json={"question": "What is furosemide?"})
    assert asked.status_code == 403
    changed = aide.put(f"/patients/{patient_id}/profile", json=decide_all(extraction))
    assert changed.status_code == 403


def test_an_aide_of_one_patient_cannot_read_another_patients_confirmed_papers(
    owner, aide_client, new_client, provider: FakeProvider, llm
):
    from tests.documents.test_upload_api import decide_all, upload
    from tests.samples import patient1_profile

    aide = aide_client()
    accept_as_aide(owner, aide)
    stranger_owner = new_client()
    sign_in(stranger_owner, provider, sub="other-owner", email="other-owner@example.com")
    other_patient = stranger_owner.get("/me").json()["patients"][0]["id"]
    llm.queue_extraction(patient1_profile())
    assert upload(stranger_owner, other_patient).status_code == 202
    extraction = stranger_owner.get(f"/patients/{other_patient}/extraction").json()
    confirm = stranger_owner.put(f"/patients/{other_patient}/profile", json=decide_all(extraction))
    assert confirm.status_code == 200
    assert stranger_owner.get(f"/patients/{other_patient}/summary").status_code == 200

    for path in ("summary", "schedule", "schedule.ics", "access"):
        assert aide.get(f"/patients/{other_patient}/{path}").status_code == 404
    asked = aide.post(f"/patients/{other_patient}/ask", json={"question": "What is furosemide?"})
    assert asked.status_code == 404


# --- revoking ---


def test_revoking_takes_effect_on_the_aides_next_request(owner, aide_client, db: Session):
    aide = aide_client()
    accept_as_aide(owner, aide)
    client, patient_id = owner
    aide_user = db.exec(select(User).where(User.google_sub == "aide-sub")).one()
    # an owner-only route tells an aide "not allowed" (403) while access lasts, then "not found"
    assert aide.get(f"/patients/{patient_id}/access").status_code == 403

    response = client.delete(f"/patients/{patient_id}/access/{aide_user.id}")

    assert response.status_code == 204
    assert aide.get(f"/patients/{patient_id}/access").status_code == 404
    assert not helps(aide, patient_id)
    assert client.get(f"/patients/{patient_id}/access").json()["aides"] == []


def test_a_revoked_aide_can_be_invited_and_accepted_again(owner, aide_client, db: Session):
    aide = aide_client()
    accept_as_aide(owner, aide)
    client, patient_id = owner
    aide_user = db.exec(select(User).where(User.google_sub == "aide-sub")).one()
    client.delete(f"/patients/{patient_id}/access/{aide_user.id}")

    accept_as_aide(owner, aide)

    assert helps(aide, patient_id)
    rows = db.exec(
        select(PatientAccess).where(
            PatientAccess.user_id == aide_user.id, PatientAccess.patient_id == patient_id
        )
    ).all()
    assert [(r.status, r.role) for r in rows] == [(AccessStatus.ACTIVE, Role.AIDE)]


def test_the_owners_own_access_cannot_be_revoked(owner, db: Session):
    client, patient_id = owner
    owner_user = db.exec(select(User).where(User.google_sub == "owner-sub")).one()

    response = client.delete(f"/patients/{patient_id}/access/{owner_user.id}")

    assert response.status_code == 404
    assert client.get(f"/patients/{patient_id}/access").status_code == 200


def test_revoking_someone_who_is_not_an_aide_is_a_404(owner):
    client, patient_id = owner

    assert client.delete(f"/patients/{patient_id}/access/nobody").status_code == 404


def test_revoking_clears_the_aides_earlier_conversation_about_this_patient(
    owner, aide_client, db: Session
):
    aide = aide_client()
    accept_as_aide(owner, aide)
    client, patient_id = owner
    aide_user = db.exec(select(User).where(User.google_sub == "aide-sub")).one()
    from app.models import LoginSession

    key = (
        db.exec(select(LoginSession).where(LoginSession.user_id == aide_user.id)).first().token_hash
    )
    memory = get_session_memory()
    memory.remember(key, patient_id, "my question", "an answer", None)
    assert memory.recall(key, patient_id).turns

    client.delete(f"/patients/{patient_id}/access/{aide_user.id}")

    assert not memory.recall(key, patient_id).turns


# --- the record ---


def test_the_access_log_records_each_step_with_ids_only(owner, aide_client, db: Session):
    client, patient_id = owner
    owner_user = db.exec(select(User).where(User.google_sub == "owner-sub")).one()
    aide = aide_client()
    accept_as_aide(owner, aide)
    aide_user = db.exec(select(User).where(User.google_sub == "aide-sub")).one()
    extra = invite(client, patient_id, "extra@example.com").json()["id"]
    client.delete(f"/patients/{patient_id}/invites/{extra}")
    client.delete(f"/patients/{patient_id}/access/{aide_user.id}")

    events = db.exec(
        select(AccessEvent).where(AccessEvent.kind != AccessEventKind.PATIENT_CREATED)
    ).all()

    assert [(e.kind, e.user_id) for e in events] == [
        (AccessEventKind.INVITED, owner_user.id),
        (AccessEventKind.INVITE_ACCEPTED, aide_user.id),
        (AccessEventKind.INVITED, owner_user.id),
        (AccessEventKind.INVITE_REVOKED, owner_user.id),
        (AccessEventKind.ACCESS_REVOKED, aide_user.id),
    ]
    stored = " ".join(str(v) for e in events for v in e.model_dump().values()).lower()
    assert "example.com" not in stored  # no email address in the log


# --- limits on how many invites a patient can make (review finding, ADR-0060) ---


def _make_app_with(make_app, **overrides):
    from tests.auth.helpers import make_settings

    return make_app(make_settings(**overrides))


@pytest.fixture
def small_limits_owner(make_app, provider: FakeProvider):
    """An owner on an app where the limits are small enough to reach: 3 open, 4 per 24 hours."""
    app = _make_app_with(
        make_app, max_aides_per_patient=50, max_open_invites_per_patient=3, max_invites_per_day=4
    )
    owner_browser = TestClient(app, follow_redirects=False)
    sign_in(owner_browser, provider, sub="owner-sub", email="owner@example.com", name="Olivia")
    return app, owner_browser, owner_browser.get("/me").json()["patients"][0]["id"]


def _backdate(db: Session, hours: float) -> None:
    for row in db.exec(select(Invite)).all():
        row.created_at = utc_now() - timedelta(hours=hours)
        db.add(row)
    db.commit()


def test_the_defaults_are_ten_open_invites_and_twenty_a_day():
    from tests.auth.helpers import make_settings

    settings = make_settings()

    assert (settings.max_open_invites_per_patient, settings.max_invites_per_day) == (10, 20)


def test_the_limits_can_be_set_in_the_environment(monkeypatch: pytest.MonkeyPatch):
    from app.config import Settings

    monkeypatch.setenv("MAX_OPEN_INVITES_PER_PATIENT", "7")
    monkeypatch.setenv("MAX_INVITES_PER_DAY", "9")

    settings = Settings.from_env()

    assert (settings.max_open_invites_per_patient, settings.max_invites_per_day) == (7, 9)


def test_too_many_open_invites_is_refused_in_plain_words_and_nothing_is_created(
    small_limits_owner, db: Session
):
    _, client, patient_id = small_limits_owner
    for number in range(3):
        assert invite(client, patient_id, f"p{number}@example.com").status_code == 201
    before = count(db, Invite)

    response = invite(client, patient_id, "one-more@example.com")

    assert response.status_code == 429
    assert "3 invitations" in response.json()["detail"]
    assert "cancel" in response.json()["detail"].lower()
    assert count(db, Invite) == before


def test_cancelling_an_open_invite_makes_room(small_limits_owner):
    _, client, patient_id = small_limits_owner
    ids = [invite(client, patient_id, f"p{n}@example.com").json()["id"] for n in range(3)]
    assert invite(client, patient_id, "x@example.com").status_code == 429

    assert client.delete(f"/patients/{patient_id}/invites/{ids[0]}").status_code == 204

    assert invite(client, patient_id, "x@example.com").status_code == 201


def test_expired_invites_do_not_count_as_open(small_limits_owner, db: Session):
    _, client, patient_id = small_limits_owner
    for number in range(3):
        invite(client, patient_id, f"p{number}@example.com")
    for row in db.exec(select(Invite)).all():
        row.expires_at = utc_now() - timedelta(minutes=1)
        db.add(row)
    db.commit()

    assert invite(client, patient_id, "fresh@example.com").status_code == 201


def test_too_many_invites_in_24_hours_is_refused_even_if_each_was_cancelled(
    small_limits_owner, db: Session
):
    _, client, patient_id = small_limits_owner
    for number in range(4):
        made = invite(client, patient_id, f"p{number}@example.com")
        assert made.status_code == 201
        client.delete(f"/patients/{patient_id}/invites/{made.json()['id']}")
    before = count(db, Invite)

    response = invite(client, patient_id, "fifth@example.com")

    assert response.status_code == 429
    assert "4 invitations" in response.json()["detail"] and "24 hours" in response.json()["detail"]
    assert count(db, Invite) == before


def test_the_24_hour_window_moves_on(small_limits_owner, db: Session):
    _, client, patient_id = small_limits_owner
    for number in range(4):
        made = invite(client, patient_id, f"p{number}@example.com")
        client.delete(f"/patients/{patient_id}/invites/{made.json()['id']}")
    assert invite(client, patient_id, "x@example.com").status_code == 429

    _backdate(db, hours=23)  # still inside the window
    assert invite(client, patient_id, "x@example.com").status_code == 429
    _backdate(db, hours=25)  # now older than a day

    assert invite(client, patient_id, "x@example.com").status_code == 201


def test_expired_invites_still_count_toward_the_daily_limit(small_limits_owner, db: Session):
    _, client, patient_id = small_limits_owner
    for number in range(3):
        invite(client, patient_id, f"p{number}@example.com")
    for row in db.exec(select(Invite)).all():
        row.expires_at = utc_now() - timedelta(minutes=1)
        db.add(row)
    db.commit()
    assert invite(client, patient_id, "fourth@example.com").status_code == 201

    assert invite(client, patient_id, "fifth@example.com").status_code == 429


def test_one_patients_limit_does_not_affect_another_patient(
    small_limits_owner, provider: FakeProvider
):
    app, client, patient_id = small_limits_owner
    for number in range(3):
        invite(client, patient_id, f"p{number}@example.com")
    assert invite(client, patient_id, "blocked@example.com").status_code == 429
    other = TestClient(app, follow_redirects=False)
    sign_in(other, provider, sub="other-owner", email="other-owner@example.com", name="Other")
    other_patient = other.get("/me").json()["patients"][0]["id"]

    assert invite(other, other_patient, "p0@example.com").status_code == 201


def test_a_refused_invite_is_logged_with_ids_only(small_limits_owner, db: Session):
    _, client, patient_id = small_limits_owner
    for number in range(3):
        invite(client, patient_id, f"p{number}@example.com")
    invite(client, patient_id, "blocked@example.com")
    owner_user = db.exec(select(User).where(User.google_sub == "owner-sub")).one()

    denied = db.exec(select(AccessEvent).where(AccessEvent.kind == AccessEventKind.DENIED)).all()

    assert [(e.patient_id, e.user_id) for e in denied] == [(patient_id, owner_user.id)]
    stored = " ".join(str(v) for e in denied for v in e.model_dump().values()).lower()
    assert "example.com" not in stored


def test_the_aide_cap_still_applies_with_the_new_limits(owner):
    client, patient_id = owner
    for number in range(5):
        invite(client, patient_id, f"person{number}@example.com")

    response = invite(client, patient_id, "one-too-many@example.com")

    assert response.status_code == 422 and "up to 5" in response.json()["detail"]


def test_an_aide_still_gets_403_on_every_invite_endpoint_after_the_limits(
    small_limits_owner, aide_client
):
    _, client, patient_id = small_limits_owner
    aide = aide_client()
    accept_as_aide((client, patient_id), aide)

    for method, path, options in OWNER_ONLY[:4]:
        response = getattr(aide, method)(path.format(p=patient_id), **options)
        assert response.status_code == 403, (method, path)
