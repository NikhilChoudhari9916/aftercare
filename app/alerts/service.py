"""Telling an aide that the patient may need help (ADR-0060).

This runs as a background job after the patient has already been answered, so nothing here can delay
or change what the patient sees. Every step that can fail is caught and recorded; a failure never
raises. The email has no health details: no question, no medicine, no condition.
"""

import logging
from datetime import timedelta

from sqlalchemy.engine import Engine
from sqlmodel import Session, select

from app.alerts.mailer import Mailer
from app.alerts.policy import ALERT_EMERGENCY
from app.config import Settings
from app.models import (
    AccessStatus,
    AideAlertSetting,
    AlertEvent,
    Patient,
    PatientAccess,
    Role,
    User,
    utc_now,
)

logger = logging.getLogger(__name__)

TEST_TIER = 0


def alert_text(patient_name: str, tier: int) -> tuple[str, str]:
    """(subject, body). Only the patient's name, never anything about their health."""
    if tier == ALERT_EMERGENCY:
        what = "may need help right now"
        ask = "Please call or check on them as soon as you can."
    else:
        what = "may need to speak to their care team soon"
        ask = "Please check in with them."
    body = (
        f"AfterCare thinks {patient_name} {what}.\n\n"
        f"{ask} If you think it is an emergency, call 911.\n\n"
        f"You are getting this because {patient_name} chose to share these alerts with you in "
        f"AfterCare. To stop them, ask {patient_name} to turn them off.\n"
    )
    return f"AfterCare: {patient_name} may need help", body


def sample_text(patient_name: str) -> tuple[str, str]:
    body = (
        f"This is a test message from AfterCare.\n\n"
        f"{patient_name} has set up alerts to you. If AfterCare thinks {patient_name} may need "
        f"help, you will get a message like this one, with no details about their health.\n\n"
        f"Nothing is wrong. You do not need to do anything.\n"
    )
    return f"AfterCare test: alerts from {patient_name}", body


def _owner_name(db: Session, patient_id: str) -> str | None:
    patient = db.get(Patient, patient_id)
    owner = db.get(User, patient.owner_user_id) if patient else None
    return owner.display_name if owner else None


def _is_active_aide(db: Session, patient_id: str, user_id: str) -> bool:
    access = db.exec(
        select(PatientAccess).where(
            PatientAccess.patient_id == patient_id,
            PatientAccess.user_id == user_id,
            PatientAccess.role == Role.AIDE,
            PatientAccess.status == AccessStatus.ACTIVE,
        )
    ).first()
    if access is None:
        return False
    return access.expires_at is None or access.expires_at > utc_now()


def _recently(db: Session, patient_id: str, aide_id: str, tier: int, minutes: int) -> bool:
    """A message of this kind (an alert, or a test) was already sent to this aide lately."""
    since = utc_now() - timedelta(minutes=minutes)
    query = select(AlertEvent).where(
        AlertEvent.patient_id == patient_id,
        AlertEvent.aide_user_id == aide_id,
        AlertEvent.sent == True,  # noqa: E712  (SQL comparison)
        AlertEvent.created_at > since,
    )
    query = query.where(AlertEvent.tier == TEST_TIER if tier == TEST_TIER else AlertEvent.tier > 0)
    return db.exec(query).first() is not None


def _send(
    db: Session, mailer: Mailer, patient_id: str, aide: User, tier: int, text: tuple[str, str]
) -> bool:
    try:
        mailer.send(aide.email, *text)
        sent = True
    except Exception as error:  # noqa: BLE001  (an email problem must never reach the patient)
        # The type only: a mail error can echo the address or part of the message.
        logger.warning(
            "could not send an alert for patient %s: %s", patient_id, type(error).__name__
        )
        sent = False
    db.add(AlertEvent(patient_id=patient_id, aide_user_id=aide.id, tier=tier, sent=sent))
    db.commit()
    return sent


def deliver_alerts(
    engine: Engine, settings: Settings, mailer: Mailer, patient_id: str, tier: int
) -> int:
    """Email each aide who chose this tier, at most once in the cooldown. Returns the number sent.

    Never raises: it runs in a background job after the patient has been answered.
    """
    try:
        sent = 0
        with Session(engine) as db:
            name = _owner_name(db, patient_id)
            if name is None:
                return 0
            wanted = AideAlertSetting.tier1 if tier == ALERT_EMERGENCY else AideAlertSetting.tier2
            settings_rows = db.exec(
                select(AideAlertSetting).where(AideAlertSetting.patient_id == patient_id, wanted)
            ).all()
            for row in settings_rows:
                aide = db.get(User, row.user_id)
                if aide is None or not _is_active_aide(db, patient_id, aide.id):
                    continue
                if _recently(db, patient_id, aide.id, tier, settings.alert_cooldown_minutes):
                    continue
                sent += _send(db, mailer, patient_id, aide, tier, alert_text(name, tier))
        return sent
    except Exception as error:  # noqa: BLE001
        logger.warning("alert delivery failed for patient %s: %s", patient_id, type(error).__name__)
        return 0


def send_test_alert(
    db: Session, settings: Settings, mailer: Mailer, patient_id: str, aide: User
) -> bool | None:
    """A clearly marked test message to one aide. None when one was sent a moment ago."""
    name = _owner_name(db, patient_id) or "Your contact"
    if _recently(db, patient_id, aide.id, TEST_TIER, settings.alert_test_cooldown_minutes):
        return None
    return _send(db, mailer, patient_id, aide, TEST_TIER, sample_text(name))
