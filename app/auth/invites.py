"""Inviting an aide, accepting, listing and revoking (ADR-0032, ADR-0060).

The patient (owner) invites an aide by Google email. The aide signs in with their own Google
account; the invite is theirs only if the verified email Google gives matches. Revoking takes
effect on the aide's next request, because every request re-reads the access row.
"""

import re
from datetime import datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, func, select

from app.alerts.mailer import Mailer, get_mailer
from app.alerts.service import send_test_alert
from app.auth.dependencies import AppSettings, CurrentUser, DbSession, require_access
from app.memory.session import SessionMemory, get_session_memory
from app.models import (
    AccessEvent,
    AccessEventKind,
    AccessStatus,
    AideAlertSetting,
    Invite,
    InviteStatus,
    LoginSession,
    PatientAccess,
    Role,
    User,
    utc_now,
)

router = APIRouter()

OwnerOnly = Annotated[PatientAccess, Depends(require_access(Role.OWNER))]
Memory = Annotated[SessionMemory, Depends(get_session_memory)]

MAX_EMAIL_CHARS = 254
INVITE_WINDOW_HOURS = 24
ALREADY_USED = "This invitation was just used or cancelled. Please refresh the page."
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class InviteIn(BaseModel):
    email: str


class InviteOut(BaseModel):
    id: str
    email: str
    created_at: datetime
    expires_at: datetime


class AlertSettingsIn(BaseModel):
    tier1: bool  # a possible emergency
    tier2: bool  # needs the care team soon


class AideOut(BaseModel):
    user_id: str
    email: str
    display_name: str
    since: datetime
    alerts: AlertSettingsIn = AlertSettingsIn(tier1=False, tier2=False)


class AccessOut(BaseModel):
    aides: list[AideOut]
    invites: list[InviteOut]


class PendingInviteOut(BaseModel):
    """What the person invited sees: who invited them, never anything about the patient's papers."""

    id: str
    invited_by: str
    expires_at: datetime


class AcceptedOut(BaseModel):
    patient_id: str
    role: Role


def _normalize(email: str) -> str:
    return email.strip().lower()


def _record(db: Session, kind: AccessEventKind, patient_id: str, user_id: str) -> None:
    # IDs only. INVITED and INVITE_REVOKED name the owner who acted; INVITE_ACCEPTED and
    # ACCESS_REVOKED name the aide the event is about.
    db.add(AccessEvent(kind=kind, patient_id=patient_id, user_id=user_id))


def _live_invites(db: Session, patient_id: str) -> list[Invite]:
    now = utc_now()
    return list(
        db.exec(
            select(Invite)
            .where(
                Invite.patient_id == patient_id,
                Invite.status == InviteStatus.PENDING,
                Invite.expires_at > now,
            )
            .order_by(Invite.created_at)
        ).all()
    )


def _invites_made_today(db: Session, patient_id: str) -> int:
    since = utc_now() - timedelta(hours=INVITE_WINDOW_HOURS)
    return db.exec(
        select(func.count())
        .select_from(Invite)
        .where(Invite.patient_id == patient_id, Invite.created_at > since)
    ).one()


def _refuse_too_many(db: Session, user: User, patient_id: str, detail: str) -> None:
    # Recorded like any other denied attempt: IDs only, never the email that was typed.
    db.add(AccessEvent(kind=AccessEventKind.DENIED, patient_id=patient_id, user_id=user.id))
    db.commit()
    raise HTTPException(status_code=429, detail=detail)


def _active_aides(db: Session, patient_id: str) -> list[tuple[PatientAccess, User]]:
    rows = db.exec(
        select(PatientAccess, User)
        .where(
            PatientAccess.patient_id == patient_id,
            PatientAccess.role == Role.AIDE,
            PatientAccess.status == AccessStatus.ACTIVE,
            PatientAccess.user_id == User.id,
        )
        .order_by(PatientAccess.created_at)
    ).all()
    return list(rows)


def _invite_out(invite: Invite) -> InviteOut:
    return InviteOut(
        id=invite.id,
        email=invite.email,
        created_at=invite.created_at,
        expires_at=invite.expires_at,
    )


@router.post("/patients/{patient_id}/invites", response_model=InviteOut, status_code=201)
def invite_aide(
    patient_id: str,
    body: InviteIn,
    access: OwnerOnly,
    user: CurrentUser,
    db: DbSession,
    settings: AppSettings,
) -> InviteOut:
    email = _normalize(body.email)
    if len(email) > MAX_EMAIL_CHARS or not _EMAIL.match(email):
        raise HTTPException(status_code=422, detail="Please enter a full email address.")
    if email == _normalize(user.email):
        raise HTTPException(status_code=422, detail="That is your own email address.")

    aides = _active_aides(db, patient_id)
    if any(_normalize(aide.email) == email for _, aide in aides):
        raise HTTPException(status_code=409, detail="That person already has access.")
    pending = _live_invites(db, patient_id)
    if any(invite.email == email for invite in pending):
        raise HTTPException(status_code=409, detail="That person has already been invited.")
    if len(aides) + len(pending) >= settings.max_aides_per_patient:
        raise HTTPException(
            status_code=422,
            detail=f"You can give access to up to {settings.max_aides_per_patient} people. "
            "Remove someone first.",
        )

    if len(pending) >= settings.max_open_invites_per_patient:
        _refuse_too_many(
            db,
            user,
            patient_id,
            f"You already have {settings.max_open_invites_per_patient} invitations waiting. "
            "Cancel one before inviting someone else.",
        )
    if _invites_made_today(db, patient_id) >= settings.max_invites_per_day:
        _refuse_too_many(
            db,
            user,
            patient_id,
            f"You can send {settings.max_invites_per_day} invitations in 24 hours, "
            "and that number has been reached. Please try again tomorrow.",
        )

    invite = Invite(
        patient_id=patient_id,
        email=email,
        invited_by_user_id=user.id,
        expires_at=utc_now() + timedelta(days=settings.invite_days),
    )
    db.add(invite)
    _record(db, AccessEventKind.INVITED, patient_id, user.id)
    db.commit()
    return _invite_out(invite)


@router.get("/patients/{patient_id}/access", response_model=AccessOut)
def list_access(patient_id: str, _access: OwnerOnly, db: DbSession) -> AccessOut:
    alerts = {
        setting.user_id: AlertSettingsIn(tier1=setting.tier1, tier2=setting.tier2)
        for setting in db.exec(
            select(AideAlertSetting).where(AideAlertSetting.patient_id == patient_id)
        ).all()
    }
    off = AlertSettingsIn(tier1=False, tier2=False)
    return AccessOut(
        aides=[
            AideOut(
                user_id=aide.id,
                email=aide.email,
                display_name=aide.display_name,
                since=row.created_at,
                alerts=alerts.get(aide.id, off),
            )
            for row, aide in _active_aides(db, patient_id)
        ],
        invites=[_invite_out(invite) for invite in _live_invites(db, patient_id)],
    )


@router.delete("/patients/{patient_id}/invites/{invite_id}", status_code=204)
def cancel_invite(
    patient_id: str, invite_id: str, _access: OwnerOnly, user: CurrentUser, db: DbSession
) -> None:
    invite = db.get(Invite, invite_id)
    if invite is None or invite.patient_id != patient_id or invite.status != InviteStatus.PENDING:
        raise HTTPException(status_code=404, detail="Not found")
    invite.status = InviteStatus.REVOKED
    db.add(invite)
    _record(db, AccessEventKind.INVITE_REVOKED, patient_id, user.id)
    db.commit()


@router.delete("/patients/{patient_id}/access/{user_id}", status_code=204)
def revoke_aide(
    patient_id: str, user_id: str, _access: OwnerOnly, db: DbSession, memory: Memory
) -> None:
    row = db.exec(
        select(PatientAccess).where(
            PatientAccess.patient_id == patient_id,
            PatientAccess.user_id == user_id,
            PatientAccess.role == Role.AIDE,
            PatientAccess.status == AccessStatus.ACTIVE,
        )
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Not found")
    row.status = AccessStatus.REVOKED
    db.add(row)
    _record(db, AccessEventKind.ACCESS_REVOKED, patient_id, user_id)
    for setting in db.exec(
        select(AideAlertSetting).where(
            AideAlertSetting.patient_id == patient_id, AideAlertSetting.user_id == user_id
        )
    ).all():
        db.delete(setting)  # an aide invited again later starts with alerts off
    db.commit()
    # The aide's earlier questions about this patient must not outlive their access (ADR-0031).
    for session in db.exec(select(LoginSession).where(LoginSession.user_id == user_id)).all():
        memory.forget_conversation(session.token_hash, patient_id)


def _active_aide(db: Session, patient_id: str, user_id: str) -> User:
    for _, aide in _active_aides(db, patient_id):
        if aide.id == user_id:
            return aide
    raise HTTPException(status_code=404, detail="Not found")


@router.put("/patients/{patient_id}/access/{user_id}/alerts", response_model=AlertSettingsIn)
def set_alerts(
    patient_id: str,
    user_id: str,
    body: AlertSettingsIn,
    _access: OwnerOnly,
    db: DbSession,
) -> AlertSettingsIn:
    """Choose which emergency alerts this aide gets. Both off is the default and removes the row."""
    _active_aide(db, patient_id, user_id)
    row = db.exec(
        select(AideAlertSetting).where(
            AideAlertSetting.patient_id == patient_id, AideAlertSetting.user_id == user_id
        )
    ).first()
    if not (body.tier1 or body.tier2):
        if row is not None:
            db.delete(row)
    else:
        row = row or AideAlertSetting(patient_id=patient_id, user_id=user_id)
        row.tier1, row.tier2, row.updated_at = body.tier1, body.tier2, utc_now()
        db.add(row)
    _record(db, AccessEventKind.ALERTS_CHANGED, patient_id, user_id)
    db.commit()
    return body


class TestAlertOut(BaseModel):
    __test__ = False  # not a pytest class
    sent: bool


@router.post("/patients/{patient_id}/access/{user_id}/test-alert", response_model=TestAlertOut)
def test_alert(
    patient_id: str,
    user_id: str,
    _access: OwnerOnly,
    db: DbSession,
    settings: AppSettings,
) -> TestAlertOut:
    """Send this aide a clearly marked test message, so the patient knows alerts will arrive."""
    aide = _active_aide(db, patient_id, user_id)
    sent = send_test_alert(db, settings, _mailer(settings), patient_id, aide)
    if sent is None:
        raise HTTPException(
            status_code=429, detail="A test message was just sent. Please wait a few minutes."
        )
    return TestAlertOut(sent=sent)


def _mailer(settings: AppSettings) -> Mailer:
    return get_mailer(settings)


@router.get("/invites/pending", response_model=list[PendingInviteOut])
def my_pending_invites(user: CurrentUser, db: DbSession) -> list[PendingInviteOut]:
    """Invitations addressed to the verified email this person signed in with."""
    now = utc_now()
    rows = db.exec(
        select(Invite, User)
        .where(
            Invite.email == _normalize(user.email),
            Invite.status == InviteStatus.PENDING,
            Invite.expires_at > now,
            Invite.invited_by_user_id == User.id,
        )
        .order_by(Invite.created_at)
    ).all()
    return [
        PendingInviteOut(
            id=invite.id, invited_by=inviter.display_name, expires_at=invite.expires_at
        )
        for invite, inviter in rows
    ]


@router.post("/invites/{invite_id}/accept", response_model=AcceptedOut)
def accept_invite(invite_id: str, user: CurrentUser, db: DbSession) -> AcceptedOut:
    invite = db.get(Invite, invite_id)
    # Not found, expired, used, or addressed to someone else all look the same, so invite IDs
    # cannot be probed.
    if (
        invite is None
        or invite.status != InviteStatus.PENDING
        or invite.expires_at <= utc_now()
        or invite.email != _normalize(user.email)
    ):
        raise HTTPException(status_code=404, detail="Not found")

    existing = db.exec(
        select(PatientAccess).where(
            PatientAccess.patient_id == invite.patient_id, PatientAccess.user_id == user.id
        )
    ).first()
    if existing is not None and existing.status == AccessStatus.ACTIVE:
        raise HTTPException(status_code=409, detail="You already have access.")

    # Claim the invite first, in one statement that only works while it is still open. Of two
    # requests at the same moment exactly one claims it; the other is told, and writes nothing.
    claimed = db.exec(
        update(Invite)
        .where(Invite.id == invite_id, Invite.status == InviteStatus.PENDING)
        .values(status=InviteStatus.ACCEPTED)
    ).rowcount
    if claimed != 1:
        db.rollback()
        raise HTTPException(status_code=409, detail=ALREADY_USED)

    if existing is not None:  # an earlier aide whose access was revoked comes back as an aide
        existing.role = Role.AIDE
        existing.status = AccessStatus.ACTIVE
        existing.expires_at = None
        existing.invited_by_user_id = invite.invited_by_user_id
        db.add(existing)
    else:
        db.add(
            PatientAccess(
                patient_id=invite.patient_id,
                user_id=user.id,
                role=Role.AIDE,
                invited_by_user_id=invite.invited_by_user_id,
            )
        )
    _record(db, AccessEventKind.INVITE_ACCEPTED, invite.patient_id, user.id)
    try:
        db.commit()
    except IntegrityError:
        # The database's own last check (one access row per patient and person) said no.
        db.rollback()
        raise HTTPException(status_code=409, detail=ALREADY_USED) from None
    return AcceptedOut(patient_id=invite.patient_id, role=Role.AIDE)
