"""Deleting a patient's data, the 30-day expiry and the invite purge (ADR-0062)."""

import json
import logging
import threading
from datetime import UTC, date, datetime, time, timedelta

import pytest
from sqlmodel import Session, SQLModel, select

import app.jobs.cleanup as cleanup
from app.config import Settings
from app.jobs.cleanup import (
    PATIENT_TABLES,
    PeriodicCleanup,
    delete_patient_data,
    discharge_date_of,
    expire_old_patients,
    main,
    purge_old_invites,
)
from app.memory.session import SessionMemory
from app.models import (
    Document,
    Invite,
    InviteStatus,
    LoginSession,
    Patient,
    PatientAccess,
    ProfileStatus,
    ProfileVersion,
    Role,
    User,
    utc_now,
)
from app.storage import get_index_file, get_pdf, patient_dir
from tests.auth.helpers import make_settings
from tests.jobs.helpers import (
    AIDE_EMAIL,
    SECRET_TEXT,
    Populated,
    make_owner,
    populate,
    rows_of,
)

TODAY = date(2026, 3, 1)


@pytest.fixture
def storage(tmp_path):
    return tmp_path / "storage"


@pytest.fixture
def cfg(storage) -> Settings:
    return make_settings(storage_dir=storage)


@pytest.fixture
def memory() -> SessionMemory:
    return SessionMemory(max_turns=10)


def _files_locked(*_args) -> None:
    raise PermissionError("file in use")


# --- the table list can never fall behind the models ---

# Tables with no `patient_id` column, each with the reason it is not deleted per patient.
TABLES_WITHOUT_PATIENT_ID = {
    "user": "the sign-in identity; kept so the person can sign in and upload again (ADR-0062)",
    "session": "a login session belongs to a person, not to a patient",
    "patient": "the patient row itself; delete_patient_data deletes it by id",
}


def test_every_table_with_a_patient_id_is_deleted_with_the_patient():
    handled = {model.__tablename__ for model in PATIENT_TABLES}
    with_patient_id = {
        name for name, table in SQLModel.metadata.tables.items() if "patient_id" in table.columns
    }

    forgotten = sorted(with_patient_id - handled)
    assert not forgotten, (
        f"These tables have a patient_id column but are not in PATIENT_TABLES in "
        f"app/jobs/cleanup.py, so a deleted patient's data would stay behind: {forgotten}. "
        f"Add each one there, children before the rows they point at."
    )
    not_per_patient = sorted(handled - with_patient_id)
    assert not not_per_patient, f"PATIENT_TABLES lists tables with no patient_id: {not_per_patient}"


def test_every_table_without_a_patient_id_is_listed_with_a_reason():
    without = {
        name
        for name, table in SQLModel.metadata.tables.items()
        if "patient_id" not in table.columns
    }

    unexplained = sorted(without - set(TABLES_WITHOUT_PATIENT_ID))
    assert not unexplained, (
        f"These tables have no patient_id column and are not in TABLES_WITHOUT_PATIENT_ID: "
        f"{unexplained}. If one holds a patient's data, give it a patient_id and add it to "
        f"PATIENT_TABLES in app/jobs/cleanup.py; if not, add it to the allowlist with a reason."
    )
    assert all(TABLES_WITHOUT_PATIENT_ID.values())


def test_the_helper_really_fills_every_table(db: Session, cfg, memory):
    """If this fails, the other tests could pass without proving that a table is deleted."""
    data = populate(db, cfg.storage_dir, memory, "alice")

    empty = [name for name, ids in rows_of(db, data.patient_id).items() if not ids]

    assert empty == []


# --- deleting one patient ---


def test_deleting_removes_every_row_the_files_and_the_conversation(db: Session, cfg, memory):
    data = populate(db, cfg.storage_dir, memory, "alice")
    assert patient_dir(cfg.storage_dir, data.patient_id).exists()

    result = delete_patient_data(db, cfg, data.patient_id, memory=memory)

    assert all(not ids for ids in rows_of(db, data.patient_id).values())
    assert not patient_dir(cfg.storage_dir, data.patient_id).exists()
    assert memory.recall(data.session_key, data.patient_id).turns == ()
    assert result.patient_found and result.files_removed and result.file_error is None
    assert result.conversations_forgotten == 2
    assert result.rows_deleted["invite"] == 1  # the aide's email address is gone
    assert result.rows_deleted["patient"] == 1
    assert not db.exec(select(Invite).where(Invite.email == AIDE_EMAIL)).all()


def test_the_report_holds_counts_and_flags_only(db: Session, cfg, memory):
    data = populate(db, cfg.storage_dir, memory, "alice")

    result = delete_patient_data(db, cfg, data.patient_id, memory=memory)

    dumped = json.dumps(result.model_dump())
    assert SECRET_TEXT not in dumped and AIDE_EMAIL not in dumped
    assert data.patient_id not in dumped


def test_the_sign_in_identities_stay_and_the_owner_gets_a_blank_patient(db: Session, cfg, memory):
    data = populate(db, cfg.storage_dir, memory, "alice")

    result = delete_patient_data(db, cfg, data.patient_id, memory=memory)

    assert db.get(User, data.owner_id) is not None
    assert db.get(User, data.aide_id) is not None
    fresh = db.exec(select(Patient).where(Patient.owner_user_id == data.owner_id)).all()
    assert len(fresh) == 1 and fresh[0].id != data.patient_id
    assert result.blank_patient_created
    access = db.exec(select(PatientAccess).where(PatientAccess.patient_id == fresh[0].id)).all()
    assert [(row.user_id, row.role) for row in access] == [(data.owner_id, Role.OWNER)]
    assert rows_of(db, fresh[0].id)["document"] == []  # blank: nothing carried over


def test_a_login_session_survives_so_the_person_can_upload_again(db: Session, cfg, memory):
    data = populate(db, cfg.storage_dir, memory, "alice")
    soon = utc_now() + timedelta(days=1)
    db.add(LoginSession(token_hash="h", user_id=data.owner_id, expires_at=soon))
    db.commit()

    delete_patient_data(db, cfg, data.patient_id, memory=memory)

    assert db.exec(select(LoginSession).where(LoginSession.token_hash == "h")).first()


def test_deleting_one_patient_leaves_another_untouched(db: Session, cfg, memory):
    alice = populate(db, cfg.storage_dir, memory, "alice")
    bob = populate(db, cfg.storage_dir, memory, "bob")
    before = rows_of(db, bob.patient_id)
    alices_aide_patient = make_owner(db, "alice-aide", AIDE_EMAIL)[1].id
    aide_own_before = rows_of(db, alices_aide_patient)

    delete_patient_data(db, cfg, alice.patient_id, memory=memory)

    assert rows_of(db, bob.patient_id) == before
    assert get_pdf(cfg.storage_dir, bob.patient_id, bob.document_id).endswith(SECRET_TEXT.encode())
    assert get_index_file(cfg.storage_dir, bob.patient_id, "index.faiss") == SECRET_TEXT.encode()
    assert len(memory.recall(bob.session_key, bob.patient_id).turns) == 1
    # Alice's aide has a patient of their own too. It is not Alice's data.
    assert rows_of(db, alices_aide_patient) == aide_own_before
    assert db.get(Patient, alices_aide_patient) is not None


def test_the_files_and_the_index_folder_really_disappear(db: Session, cfg, memory):
    data = populate(db, cfg.storage_dir, memory, "alice")
    folder = patient_dir(cfg.storage_dir, data.patient_id)
    assert {p.name for p in folder.iterdir()} == {"documents", "index"}

    delete_patient_data(db, cfg, data.patient_id, memory=memory)

    assert not folder.exists()
    assert list(cfg.storage_dir.rglob("*.pdf")) == []
    assert list(cfg.storage_dir.rglob("index.faiss")) == []


def test_running_it_twice_is_fine(db: Session, cfg, memory):
    data = populate(db, cfg.storage_dir, memory, "alice")
    first = delete_patient_data(db, cfg, data.patient_id, memory=memory)
    patients_after_first = {p.id for p in db.exec(select(Patient)).all()}

    second = delete_patient_data(db, cfg, data.patient_id, memory=memory)

    assert first.patient_found and not second.patient_found
    assert sum(second.rows_deleted.values()) == 0
    assert not second.blank_patient_created  # a second blank patient would be wrong
    assert {p.id for p in db.exec(select(Patient)).all()} == patients_after_first
    assert second.files_removed


def test_two_deletions_that_race_give_the_owner_only_one_blank_patient(
    db: Session, cfg, memory, monkeypatch
):
    """Both runs saw the patient before either removed it; only the one that removed it counts."""
    data = populate(db, cfg.storage_dir, memory, "alice")
    stale = db.get(Patient, data.patient_id)
    delete_patient_data(db, cfg, data.patient_id, memory=memory)
    monkeypatch.setattr(db, "get", lambda *_args, **_kwargs: stale)  # the late run's early look

    late = delete_patient_data(db, cfg, data.patient_id, memory=memory)
    monkeypatch.undo()

    assert not late.blank_patient_created
    assert len(db.exec(select(Patient).where(Patient.owner_user_id == data.owner_id)).all()) == 1


def test_a_patient_that_never_existed_is_not_an_error(db: Session, cfg, memory):
    result = delete_patient_data(db, cfg, "00000000-0000-4000-8000-000000000000", memory=memory)

    assert not result.patient_found and result.files_removed


def test_without_a_blank_patient_the_owner_is_left_with_none(db: Session, cfg, memory):
    data = populate(db, cfg.storage_dir, memory, "alice")

    delete_patient_data(db, cfg, data.patient_id, memory=memory, blank_patient=False)

    assert db.exec(select(Patient).where(Patient.owner_user_id == data.owner_id)).all() == []


def test_a_database_failure_rolls_everything_back_and_keeps_the_files(
    db: Session, cfg, memory, monkeypatch
):
    data = populate(db, cfg.storage_dir, memory, "alice")
    before = rows_of(db, data.patient_id)

    def fail() -> None:
        raise RuntimeError("disk full")

    monkeypatch.setattr(db, "commit", fail)
    with pytest.raises(RuntimeError):
        delete_patient_data(db, cfg, data.patient_id, memory=memory)
    monkeypatch.undo()

    assert rows_of(db, data.patient_id) == before
    assert patient_dir(cfg.storage_dir, data.patient_id).exists()  # files only after the commit
    assert len(memory.recall(data.session_key, data.patient_id).turns) == 1


def test_files_that_cannot_be_deleted_are_reported_loudly_and_a_retry_finishes_it(
    db: Session, cfg, memory, monkeypatch, caplog
):
    data = populate(db, cfg.storage_dir, memory, "alice")
    real = cleanup.delete_patient_files

    monkeypatch.setattr(cleanup, "delete_patient_files", _files_locked)
    with caplog.at_level(logging.ERROR):
        result = delete_patient_data(db, cfg, data.patient_id, memory=memory)

    assert not result.files_removed and result.file_error == "PermissionError"
    assert all(not ids for ids in rows_of(db, data.patient_id).values())  # the rows are gone
    errors = [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR]
    assert errors and data.patient_id in errors[0] and "NOT DELETED" in errors[0]

    monkeypatch.setattr(cleanup, "delete_patient_files", real)
    retry = delete_patient_data(db, cfg, data.patient_id, memory=memory)
    assert retry.files_removed and not patient_dir(cfg.storage_dir, data.patient_id).exists()


# --- the discharge date ---


def _bare_patient(db: Session, name: str, discharge: str | None = None, *, confirmed=True):
    """A signed-in person; with `discharge` set, one who also has a profile version."""
    user, patient = make_owner(db, name)
    if discharge is not None:
        document = Document(patient_id=patient.id, page_count=1)
        db.add(document)
        db.flush()
        status = ProfileStatus.CONFIRMED if confirmed else ProfileStatus.DRAFT
        db.add(
            ProfileVersion(
                patient_id=patient.id,
                document_id=document.id,
                version=1,
                status=status,
                discharge_date=discharge,
            )
        )
        db.commit()
    return user, patient


def test_the_date_comes_from_the_newest_confirmed_version(db: Session):
    _, patient = _bare_patient(db, "alice", "2026-01-01")

    assert discharge_date_of(db, patient) == date(2026, 1, 1)


def test_the_patient_column_wins_when_something_has_set_it(db: Session):
    _, patient = _bare_patient(db, "alice", "2026-01-01")
    patient.discharge_date = date(2026, 2, 2)

    assert discharge_date_of(db, patient) == date(2026, 2, 2)


@pytest.mark.parametrize("text", ["", "not a date", "2026-13-45", "March 3rd"])
def test_an_unreadable_date_is_none_never_a_guess(db: Session, text):
    _, patient = _bare_patient(db, "alice", text)

    assert discharge_date_of(db, patient) is None


def test_no_profile_at_all_is_none(db: Session):
    _, patient = _bare_patient(db, "alice")

    assert discharge_date_of(db, patient) is None


def test_a_draft_date_is_not_used(db: Session):
    _, patient = _bare_patient(db, "alice", "2026-01-01", confirmed=False)

    assert discharge_date_of(db, patient) is None


# --- expiry ---


def _discharged(db: Session, cfg, memory, name: str, day: date) -> Populated:
    return populate(db, cfg.storage_dir, memory, name, discharge=day.isoformat())


def test_day_30_is_kept_and_day_31_is_deleted(db: Session, cfg, memory):
    on_day_30 = _discharged(db, cfg, memory, "alice", TODAY - timedelta(days=30))
    on_day_31 = _discharged(db, cfg, memory, "bob", TODAY - timedelta(days=31))
    on_day_0 = _discharged(db, cfg, memory, "carol", TODAY)

    result = expire_old_patients(db, cfg, TODAY, memory=memory)

    assert result.patients_deleted == 1
    assert db.get(Patient, on_day_31.patient_id) is None
    assert not patient_dir(cfg.storage_dir, on_day_31.patient_id).exists()
    assert db.get(Patient, on_day_30.patient_id) is not None
    assert patient_dir(cfg.storage_dir, on_day_30.patient_id).exists()
    assert db.get(Patient, on_day_0.patient_id) is not None


def test_the_retention_setting_moves_the_boundary(db: Session, storage, memory):
    short = make_settings(storage_dir=storage, patient_retention_days=7)
    kept = _discharged(db, short, memory, "alice", TODAY - timedelta(days=7))
    gone = _discharged(db, short, memory, "bob", TODAY - timedelta(days=8))

    expire_old_patients(db, short, TODAY, memory=memory)

    assert db.get(Patient, kept.patient_id) is not None
    assert db.get(Patient, gone.patient_id) is None


def test_a_patient_with_no_discharge_date_is_skipped_and_counted(db: Session, cfg, memory):
    _, signed_in_only = _bare_patient(db, "alice")
    undated = populate(db, cfg.storage_dir, memory, "bob", discharge=None)
    old = _discharged(db, cfg, memory, "carol", TODAY - timedelta(days=400))

    result = expire_old_patients(db, cfg, TODAY, memory=memory)

    assert db.get(Patient, signed_in_only.id) is not None
    assert db.get(Patient, undated.patient_id) is not None
    assert patient_dir(cfg.storage_dir, undated.patient_id).exists()
    assert db.get(Patient, old.patient_id) is None
    assert result.patients_deleted == 1
    # alice, bob, and the own patients of bob's and carol's aides have no date. Carol's new blank
    # patient did not exist when the run started.
    assert result.skipped_no_discharge_date == 4


# --- the guard: papers uploaded recently are not deleted on the strength of a date alone ---


def _at(day: date) -> datetime:
    return datetime.combine(day, time(12, 0), tzinfo=UTC)


def test_an_old_date_with_a_recent_upload_is_kept_and_counted(db: Session, cfg, memory):
    """The date was misread (or mistyped) and confirmed; the papers were uploaded last week."""
    kept = populate(
        db,
        cfg.storage_dir,
        memory,
        "alice",
        discharge=(TODAY - timedelta(days=400)).isoformat(),
        uploaded=_at(TODAY - timedelta(days=7)),
    )

    result = expire_old_patients(db, cfg, TODAY, memory=memory)

    assert result.patients_deleted == 0 and result.skipped_recent_upload == 1
    assert db.get(Patient, kept.patient_id) is not None
    assert patient_dir(cfg.storage_dir, kept.patient_id).exists()


def test_a_recent_date_with_an_old_upload_is_kept_and_not_counted_as_guarded(
    db: Session, cfg, memory
):
    kept = populate(
        db,
        cfg.storage_dir,
        memory,
        "alice",
        discharge=(TODAY - timedelta(days=5)).isoformat(),
        uploaded=_at(TODAY - timedelta(days=400)),
    )

    result = expire_old_patients(db, cfg, TODAY, memory=memory)

    assert result.patients_deleted == 0 and result.skipped_recent_upload == 0
    assert db.get(Patient, kept.patient_id) is not None


def test_an_old_date_and_an_old_upload_is_deleted(db: Session, cfg, memory):
    gone = populate(
        db,
        cfg.storage_dir,
        memory,
        "alice",
        discharge=(TODAY - timedelta(days=400)).isoformat(),
        uploaded=_at(TODAY - timedelta(days=400)),
    )

    result = expire_old_patients(db, cfg, TODAY, memory=memory)

    assert result.patients_deleted == 1 and result.skipped_recent_upload == 0
    assert db.get(Patient, gone.patient_id) is None


def test_the_upload_boundary_day_30_is_kept_and_day_31_is_deleted(db: Session, cfg, memory):
    old_date = (TODAY - timedelta(days=400)).isoformat()
    on_day_30 = populate(
        db, cfg.storage_dir, memory, "alice", discharge=old_date,
        uploaded=_at(TODAY - timedelta(days=30)),
    )  # fmt: skip
    on_day_31 = populate(
        db, cfg.storage_dir, memory, "bob", discharge=old_date,
        uploaded=_at(TODAY - timedelta(days=31)),
    )  # fmt: skip

    result = expire_old_patients(db, cfg, TODAY, memory=memory)

    assert db.get(Patient, on_day_30.patient_id) is not None
    assert db.get(Patient, on_day_31.patient_id) is None
    assert (result.patients_deleted, result.skipped_recent_upload) == (1, 1)


def test_a_patient_with_no_document_is_kept_when_the_date_says_delete(db: Session, cfg, memory):
    _, patient = make_owner(db, "alice")
    patient.discharge_date = TODAY - timedelta(days=400)  # set on the patient, with no papers
    db.add(patient)
    db.commit()

    result = expire_old_patients(db, cfg, TODAY, memory=memory)

    assert db.get(Patient, patient.id) is not None
    assert result.patients_deleted == 0 and result.skipped_recent_upload == 1


def test_the_newest_upload_decides_not_the_first(db: Session, cfg, memory):
    """An old first upload, then a new one: the patient is still using the app."""
    data = populate(
        db,
        cfg.storage_dir,
        memory,
        "alice",
        discharge=(TODAY - timedelta(days=400)).isoformat(),
        uploaded=_at(TODAY - timedelta(days=400)),
    )
    db.add(Document(patient_id=data.patient_id, page_count=1, uploaded_at=_at(TODAY)))
    db.commit()

    result = expire_old_patients(db, cfg, TODAY, memory=memory)

    assert db.get(Patient, data.patient_id) is not None
    assert result.patients_deleted == 0 and result.skipped_recent_upload == 1


def test_the_guard_does_not_apply_to_a_deletion_the_patient_asks_for(db: Session, cfg, memory):
    data = populate(
        db, cfg.storage_dir, memory, "alice", discharge=TODAY.isoformat(), uploaded=_at(TODAY)
    )

    result = delete_patient_data(db, cfg, data.patient_id, memory=memory)

    assert result.patient_found and db.get(Patient, data.patient_id) is None


def test_an_absurdly_late_date_does_not_crash_or_delete(db: Session, cfg, memory):
    far = populate(db, cfg.storage_dir, memory, "alice", discharge="9999-12-31")

    result = expire_old_patients(db, cfg, TODAY, memory=memory)

    assert db.get(Patient, far.patient_id) is not None and result.patients_deleted == 0


def test_expiry_twice_deletes_nothing_the_second_time(db: Session, cfg, memory):
    _discharged(db, cfg, memory, "alice", TODAY - timedelta(days=90))

    first = expire_old_patients(db, cfg, TODAY, memory=memory)
    second = expire_old_patients(db, cfg, TODAY, memory=memory)

    assert (first.patients_deleted, second.patients_deleted) == (1, 0)


def test_an_expired_owner_keeps_their_account_and_gets_a_blank_patient(db: Session, cfg, memory):
    old = _discharged(db, cfg, memory, "alice", TODAY - timedelta(days=90))

    expire_old_patients(db, cfg, TODAY, memory=memory)

    assert db.get(User, old.owner_id) is not None
    fresh = db.exec(select(Patient).where(Patient.owner_user_id == old.owner_id)).all()
    assert len(fresh) == 1 and fresh[0].id != old.patient_id


def test_a_file_failure_during_expiry_is_counted(db: Session, cfg, memory, monkeypatch):
    _discharged(db, cfg, memory, "alice", TODAY - timedelta(days=90))
    monkeypatch.setattr(cleanup, "delete_patient_files", _files_locked)

    assert expire_old_patients(db, cfg, TODAY, memory=memory).file_failures == 1


# --- old invitations (FIND-001) ---


def _invite(db: Session, owner: User, patient: Patient, email: str, status, created, expires):
    row = Invite(
        patient_id=patient.id,
        email=email,
        invited_by_user_id=owner.id,
        status=status,
        created_at=created,
        expires_at=expires,
    )
    db.add(row)
    db.commit()
    return row.id


def test_old_finished_invites_are_purged_and_live_ones_are_kept(db: Session, cfg):
    owner, patient = _bare_patient(db, "alice", "2026-02-25")  # a living patient
    now = utc_now()
    old, recent, week = now - timedelta(days=45), now - timedelta(days=5), timedelta(days=7)
    accepted_old = _invite(db, owner, patient, "a@x.org", InviteStatus.ACCEPTED, old, old + week)
    revoked_old = _invite(db, owner, patient, "b@x.org", InviteStatus.REVOKED, old, old + week)
    expired_old = _invite(db, owner, patient, "c@x.org", InviteStatus.PENDING, old, old + week)
    accepted_recent = _invite(
        db, owner, patient, "d@x.org", InviteStatus.ACCEPTED, recent, recent + week
    )
    pending_live = _invite(db, owner, patient, "e@x.org", InviteStatus.PENDING, now, now + week)
    expired_recently = _invite(
        db, owner, patient, "f@x.org", InviteStatus.PENDING, recent, recent + week
    )

    purged = purge_old_invites(db, cfg, date.today())

    left = {row.id for row in db.exec(select(Invite)).all()}
    assert purged == 3
    assert left == {accepted_recent, pending_live, expired_recently}
    assert not {accepted_old, revoked_old, expired_old} & left
    assert db.get(Patient, patient.id) is not None  # the patient is untouched


def test_the_invite_cutoff_is_exact(db: Session, cfg):
    owner, patient = _bare_patient(db, "alice", "2026-02-25")
    cutoff = datetime.combine(TODAY, time.min, tzinfo=UTC) - timedelta(days=30)
    inside, outside = cutoff + timedelta(seconds=1), cutoff - timedelta(seconds=1)
    keep = _invite(db, owner, patient, "k@x.org", InviteStatus.REVOKED, inside, inside)
    drop = _invite(db, owner, patient, "d@x.org", InviteStatus.REVOKED, outside, outside)

    purge_old_invites(db, cfg, TODAY)

    assert {row.id for row in db.exec(select(Invite)).all()} == {keep}
    assert db.get(Invite, drop) is None


def test_expiry_also_purges_invites_and_reports_the_count(db: Session, cfg, memory):
    owner, patient = _bare_patient(db, "alice")
    old = utc_now() - timedelta(days=60)
    _invite(db, owner, patient, "gone@x.org", InviteStatus.ACCEPTED, old, old + timedelta(days=7))

    result = expire_old_patients(db, cfg, date.today(), memory=memory)

    assert result.invites_purged == 1
    assert db.exec(select(Invite)).all() == []


# --- logs ---


def test_nothing_in_the_logs_contains_patient_text(db: Session, cfg, memory, caplog, monkeypatch):
    first = populate(db, cfg.storage_dir, memory, "alice", discharge="2025-12-01")
    populate(db, cfg.storage_dir, memory, "bob", discharge="2025-12-02")

    with caplog.at_level(logging.DEBUG):
        delete_patient_data(db, cfg, first.patient_id, memory=memory)
        monkeypatch.setattr(cleanup, "delete_patient_files", _files_locked)  # the error path too
        expire_old_patients(db, cfg, TODAY, memory=memory)

    assert caplog.records, "the run should have logged something"
    assert any(r.levelno == logging.ERROR for r in caplog.records)
    assert SECRET_TEXT not in caplog.text
    assert AIDE_EMAIL not in caplog.text
    assert "example.com" not in caplog.text  # no email address at all


# --- the periodic run and the command ---


def test_the_periodic_run_runs_at_once_repeats_and_stops():
    ran = threading.Semaphore(0)
    calls: list[int] = []

    def work() -> None:
        calls.append(1)
        ran.release()
        if len(calls) == 2:
            raise RuntimeError("a bad run must not end the schedule")

    job = PeriodicCleanup(work, interval_seconds=0.01)
    job.start()
    for _ in range(3):
        assert ran.acquire(timeout=5)
    job.stop()

    assert len(calls) >= 3
    assert not job._thread.is_alive()


def test_the_command_prints_counts_only(db: Session, cfg, memory, capsys, monkeypatch):
    old = (date.today() - timedelta(days=90)).isoformat()
    populate(db, cfg.storage_dir, memory, "alice", discharge=old)
    monkeypatch.setattr(cleanup, "get_engine", lambda: db.get_bind())
    monkeypatch.setattr(cleanup, "get_settings", lambda: cfg)
    monkeypatch.setattr(cleanup, "get_session_memory", lambda: memory)

    code = main()

    printed = json.loads(capsys.readouterr().out)
    assert code == 0
    assert printed["patients_deleted"] == 1
    assert set(printed) == {
        "patients_deleted",
        "skipped_no_discharge_date",
        "skipped_recent_upload",
        "file_failures",
        "invites_purged",
        "traces_purged",
    }
