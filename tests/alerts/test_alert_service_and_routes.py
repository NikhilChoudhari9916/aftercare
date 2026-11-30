"""Alert settings, the test message, and the sending rules (ADR-0060)."""

from datetime import timedelta
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.alerts.mailer import FileMailer
from app.alerts.service import alert_text, deliver_alerts, sample_text
from app.config import Settings, get_settings
from app.models import (
    AccessEvent,
    AccessEventKind,
    AccessStatus,
    AideAlertSetting,
    AlertEvent,
    PatientAccess,
    User,
    utc_now,
)
from tests.auth.test_invites import (  # noqa: F401  (fixtures used by the tests below)
    accept_as_aide,
    aide_client,
    owner,
)

TIER1, TIER2 = 1, 2


class Recording:
    """A mailer that remembers what it was asked to send."""

    def __init__(self, fail: bool = False) -> None:
        self.sent: list[tuple[str, str, str]] = []
        self.fail = fail

    def send(self, to: str, subject: str, body: str) -> None:
        if self.fail:
            raise ConnectionError("smtp.example.com refused aide@example.com")
        self.sent.append((to, subject, body))


@pytest.fixture
def team(owner, aide_client, db: Session):  # noqa: F811
    """An owner with one accepted aide: (owner client, patient id, aide user, aide client)."""
    client, patient_id = owner
    aide = aide_client()
    accept_as_aide(owner, aide)
    aide_user = db.exec(select(User).where(User.google_sub == "aide-sub")).one()
    return client, patient_id, aide_user, aide


def set_alerts(client: TestClient, patient_id: str, user_id: str, **choice):
    return client.put(
        f"/patients/{patient_id}/access/{user_id}/alerts",
        json={"tier1": choice.get("tier1", False), "tier2": choice.get("tier2", False)},
    )


def deliver(db: Session, mailer, patient_id: str, tier: int, settings: Settings | None = None):
    return deliver_alerts(db.get_bind(), settings or Settings(), mailer, patient_id, tier)


# --- the patient's choices ---


def test_alerts_are_off_for_a_new_aide(team):
    client, patient_id, aide_user, _ = team

    (aide,) = client.get(f"/patients/{patient_id}/access").json()["aides"]

    assert aide["alerts"] == {"tier1": False, "tier2": False}


def test_the_patient_turns_emergency_alerts_on_and_the_list_shows_it(team, db: Session):
    client, patient_id, aide_user, _ = team

    response = set_alerts(client, patient_id, aide_user.id, tier1=True)

    assert response.status_code == 200
    (aide,) = client.get(f"/patients/{patient_id}/access").json()["aides"]
    assert aide["alerts"] == {"tier1": True, "tier2": False}
    event = db.exec(
        select(AccessEvent).where(AccessEvent.kind == AccessEventKind.ALERTS_CHANGED)
    ).one()
    assert (event.patient_id, event.user_id) == (patient_id, aide_user.id)


def test_care_team_alerts_are_a_separate_choice(team):
    client, patient_id, aide_user, _ = team

    set_alerts(client, patient_id, aide_user.id, tier1=True, tier2=True)

    (aide,) = client.get(f"/patients/{patient_id}/access").json()["aides"]
    assert aide["alerts"] == {"tier1": True, "tier2": True}


def test_turning_both_off_removes_the_setting(team, db: Session):
    client, patient_id, aide_user, _ = team
    set_alerts(client, patient_id, aide_user.id, tier1=True)

    set_alerts(client, patient_id, aide_user.id)

    assert db.exec(select(AideAlertSetting)).all() == []


def test_an_aide_cannot_change_alert_settings_or_send_a_test(team):
    client, patient_id, aide_user, aide = team

    assert (
        aide.put(
            f"/patients/{patient_id}/access/{aide_user.id}/alerts",
            json={"tier1": True, "tier2": True},
        ).status_code
        == 403
    )
    assert aide.post(f"/patients/{patient_id}/access/{aide_user.id}/test-alert").status_code == 403


def test_settings_for_someone_who_is_not_an_aide_of_this_patient_are_a_404(team):
    client, patient_id, _, _ = team

    assert set_alerts(client, patient_id, "nobody", tier1=True).status_code == 404
    assert client.post(f"/patients/{patient_id}/access/nobody/test-alert").status_code == 404


def test_revoking_an_aide_removes_their_alert_settings_and_a_new_invite_starts_off(
    team,
    db: Session,
    owner,  # noqa: F811
):
    client, patient_id, aide_user, aide = team
    set_alerts(client, patient_id, aide_user.id, tier1=True, tier2=True)

    client.delete(f"/patients/{patient_id}/access/{aide_user.id}")
    assert db.exec(select(AideAlertSetting)).all() == []
    accept_as_aide(owner, aide)

    (again,) = client.get(f"/patients/{patient_id}/access").json()["aides"]
    assert again["alerts"] == {"tier1": False, "tier2": False}


# --- the message ---


def test_the_message_names_the_patient_and_says_nothing_about_their_health():
    subject, body = alert_text("Olivia Owner", TIER1)

    assert "Olivia Owner" in subject and "Olivia Owner" in body
    assert "call 911" in body and "may need help right now" in body
    for word in ("chest", "medicine", "dose", "furosemide", "symptom", "question", "papers"):
        assert word not in (subject + body).lower()


def test_a_care_team_alert_is_softer_and_still_has_no_health_details():
    _, body = alert_text("Olivia Owner", TIER2)

    assert "care team" in body and "right now" not in body


def test_the_test_message_says_nothing_is_wrong():
    subject, body = sample_text("Olivia Owner")

    assert "test" in subject.lower() and "Nothing is wrong" in body


# --- who gets an alert ---


def test_an_emergency_goes_to_an_aide_who_chose_emergency_alerts(team, db: Session):
    client, patient_id, aide_user, _ = team
    set_alerts(client, patient_id, aide_user.id, tier1=True)
    mailer = Recording()

    sent = deliver(db, mailer, patient_id, TIER1)

    assert sent == 1
    assert [to for to, _, _ in mailer.sent] == ["aide@example.com"]


def test_an_aide_who_never_chose_alerts_gets_nothing(team, db: Session):
    _, patient_id, _, _ = team
    mailer = Recording()

    assert deliver(db, mailer, patient_id, TIER1) == 0 and mailer.sent == []


def test_a_care_team_alert_does_not_go_to_an_aide_who_chose_emergencies_only(team, db: Session):
    client, patient_id, aide_user, _ = team
    set_alerts(client, patient_id, aide_user.id, tier1=True, tier2=False)
    mailer = Recording()

    assert deliver(db, mailer, patient_id, TIER2) == 0 and mailer.sent == []


def test_a_care_team_alert_goes_to_an_aide_who_chose_it(team, db: Session):
    client, patient_id, aide_user, _ = team
    set_alerts(client, patient_id, aide_user.id, tier1=False, tier2=True)
    mailer = Recording()

    assert deliver(db, mailer, patient_id, TIER2) == 1
    assert deliver(db, Recording(), patient_id, TIER1) == 0  # and they did not choose emergencies


def test_a_revoked_aide_is_not_emailed_even_if_a_setting_was_left_behind(team, db: Session):
    client, patient_id, aide_user, _ = team
    set_alerts(client, patient_id, aide_user.id, tier1=True)
    access = db.exec(
        select(PatientAccess).where(
            PatientAccess.patient_id == patient_id, PatientAccess.user_id == aide_user.id
        )
    ).one()
    access.status = AccessStatus.REVOKED
    db.add(access)
    db.commit()
    mailer = Recording()

    assert deliver(db, mailer, patient_id, TIER1) == 0 and mailer.sent == []


def test_an_aide_whose_access_has_expired_is_not_emailed(team, db: Session):
    client, patient_id, aide_user, _ = team
    set_alerts(client, patient_id, aide_user.id, tier1=True)
    access = db.exec(
        select(PatientAccess).where(
            PatientAccess.patient_id == patient_id, PatientAccess.user_id == aide_user.id
        )
    ).one()
    access.expires_at = utc_now() - timedelta(minutes=1)
    db.add(access)
    db.commit()

    assert deliver(db, Recording(), patient_id, TIER1) == 0


def test_another_patients_aide_is_never_emailed(team, db: Session, owner):  # noqa: F811
    client, patient_id, aide_user, _ = team
    set_alerts(client, patient_id, aide_user.id, tier1=True)
    mailer = Recording()

    assert deliver(db, mailer, "some-other-patient", TIER1) == 0 and mailer.sent == []


# --- not too many emails ---


def test_the_same_aide_is_emailed_at_most_once_in_the_cooldown(team, db: Session):
    client, patient_id, aide_user, _ = team
    set_alerts(client, patient_id, aide_user.id, tier1=True, tier2=True)
    mailer = Recording()

    first = deliver(db, mailer, patient_id, TIER1)
    second = deliver(db, mailer, patient_id, TIER1)
    third = deliver(db, mailer, patient_id, TIER2)  # a different tier shares the same cooldown

    assert (first, second, third) == (1, 0, 0) and len(mailer.sent) == 1


def test_after_the_cooldown_the_next_alert_is_sent(team, db: Session):
    client, patient_id, aide_user, _ = team
    set_alerts(client, patient_id, aide_user.id, tier1=True)
    mailer = Recording()
    deliver(db, mailer, patient_id, TIER1)
    earlier = db.exec(select(AlertEvent)).one()
    earlier.created_at = utc_now() - timedelta(minutes=31)
    db.add(earlier)
    db.commit()

    assert deliver(db, mailer, patient_id, TIER1) == 1 and len(mailer.sent) == 2


def test_a_failed_email_is_recorded_never_raised_and_does_not_start_the_cooldown(
    team, db: Session, caplog: pytest.LogCaptureFixture
):
    client, patient_id, aide_user, _ = team
    set_alerts(client, patient_id, aide_user.id, tier1=True)

    failed = deliver(db, Recording(fail=True), patient_id, TIER1)
    retried = deliver(db, Recording(), patient_id, TIER1)

    assert (failed, retried) == (0, 1)
    assert [e.sent for e in db.exec(select(AlertEvent).order_by(AlertEvent.created_at))] == [
        False,
        True,
    ]
    assert "aide@example.com" not in caplog.text  # the error type only, never the address


def test_the_record_of_an_alert_holds_ids_the_tier_and_the_result_only(team, db: Session):
    client, patient_id, aide_user, _ = team
    set_alerts(client, patient_id, aide_user.id, tier1=True)
    deliver(db, Recording(), patient_id, TIER1)

    event = db.exec(select(AlertEvent)).one()

    assert set(AlertEvent.model_fields) == {
        "id",
        "patient_id",
        "aide_user_id",
        "tier",
        "sent",
        "created_at",
    }
    assert (event.patient_id, event.aide_user_id, event.tier, event.sent) == (
        patient_id,
        aide_user.id,
        TIER1,
        True,
    )


# --- the test message ---


@pytest.fixture
def outbox(app: FastAPI, settings: Settings, tmp_path: Path) -> Path:
    folder = tmp_path / "outbox"
    changed = settings.model_copy(update={"alerts_outbox_dir": folder})
    app.dependency_overrides[get_settings] = lambda: changed
    return folder


def test_the_patient_can_send_an_aide_a_marked_test_message(team, outbox: Path, db: Session):
    client, patient_id, aide_user, _ = team

    response = client.post(f"/patients/{patient_id}/access/{aide_user.id}/test-alert")

    assert response.status_code == 200 and response.json() == {"sent": True}
    (written,) = outbox.glob("*.txt")
    text = written.read_text(encoding="utf-8")
    assert "To: aide@example.com" in text and "test message" in text
    assert db.exec(select(AlertEvent)).one().tier == 0


def test_a_second_test_message_straight_away_is_refused(team, outbox: Path):
    client, patient_id, aide_user, _ = team
    url = f"/patients/{patient_id}/access/{aide_user.id}/test-alert"
    client.post(url)

    again = client.post(url)

    assert again.status_code == 429 and len(list(outbox.glob("*.txt"))) == 1


def test_a_test_message_does_not_use_up_the_real_alert_cooldown(team, outbox: Path, db: Session):
    client, patient_id, aide_user, _ = team
    set_alerts(client, patient_id, aide_user.id, tier1=True)
    client.post(f"/patients/{patient_id}/access/{aide_user.id}/test-alert")

    assert deliver(db, FileMailer(outbox), patient_id, TIER1) == 1
