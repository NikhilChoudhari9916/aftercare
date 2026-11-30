"""Through the real endpoints: a flagged line is shown, must be looked at, and stays on the Summary.

(ADR-0051.) A medicine missing from the extraction is simulated by a fake model that leaves
furosemide out of Patient 1's list.
"""

from collections.abc import Callable

from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.models import PatientAccess, PossibleMissedLine, ProfileStatus, ProfileVersion, Role, User
from tests.auth.helpers import FakeProvider, sign_in
from tests.documents.test_upload_api import decide_all, owner, upload
from tests.fakes import FakeLLM
from tests.samples import patient1_profile


def upload_without_furosemide(client: TestClient, provider: FakeProvider, llm: FakeLLM):
    patient_id = owner(client, provider)
    profile = patient1_profile()
    llm.queue_extraction(
        profile.model_copy(
            update={
                "medicines": [m for m in profile.medicines if m.name_as_written != "furosemide"]
            }
        )
    )
    assert upload(client, patient_id).status_code == 202
    return patient_id, client.get(f"/patients/{patient_id}/extraction").json()


def test_a_missing_medicine_is_flagged_on_the_draft(
    client: TestClient, provider: FakeProvider, llm: FakeLLM
):
    _, extraction = upload_without_furosemide(client, provider, llm)

    (line,) = extraction["possible_missed_lines"]
    assert line["page"] == 1 and "furosemide" in line["excerpt"].lower()


def test_a_complete_extraction_has_no_flag_and_needs_no_tick(
    client: TestClient, provider: FakeProvider, llm: FakeLLM
):
    patient_id = owner(client, provider)
    llm.queue_extraction(patient1_profile())
    upload(client, patient_id)
    extraction = client.get(f"/patients/{patient_id}/extraction").json()

    assert extraction["possible_missed_lines"] == []
    assert (
        client.put(f"/patients/{patient_id}/profile", json=decide_all(extraction)).status_code
        == 200
    )


def test_confirming_without_looking_at_the_flagged_lines_is_refused(
    client: TestClient, provider: FakeProvider, llm: FakeLLM, db: Session
):
    patient_id, extraction = upload_without_furosemide(client, provider, llm)

    response = client.put(f"/patients/{patient_id}/profile", json=decide_all(extraction))

    assert response.status_code == 422
    assert "tick the box" in response.json()["detail"]
    version = db.exec(select(ProfileVersion).where(ProfileVersion.patient_id == patient_id)).one()
    assert version.status == ProfileStatus.DRAFT  # nothing was confirmed or changed


def test_confirming_after_ticking_the_box_works_and_records_it(
    client: TestClient, provider: FakeProvider, llm: FakeLLM, db: Session
):
    patient_id, extraction = upload_without_furosemide(client, provider, llm)

    response = client.put(
        f"/patients/{patient_id}/profile",
        json={**decide_all(extraction), "acknowledged_missed_lines": True},
    )

    assert response.status_code == 200
    assert [r.acknowledged for r in db.exec(select(PossibleMissedLine)).all()] == [True]


def test_the_lines_stay_on_the_summary_after_confirming_but_an_aide_cannot_see_it(
    client: TestClient,
    new_client: Callable[[], TestClient],
    provider: FakeProvider,
    llm: FakeLLM,
    db: Session,
):
    patient_id, extraction = upload_without_furosemide(client, provider, llm)
    client.put(
        f"/patients/{patient_id}/profile",
        json={**decide_all(extraction), "acknowledged_missed_lines": True},
    )
    aide = new_client()
    sign_in(aide, provider, sub="aide", email="aide@example.com")
    aide_user = db.exec(select(User).where(User.google_sub == "aide")).one()
    db.add(PatientAccess(patient_id=patient_id, user_id=aide_user.id, role=Role.AIDE))
    db.commit()

    summary = client.get(f"/patients/{patient_id}/summary").json()
    (line,) = summary["possible_missed_lines"]
    assert "furosemide" in line["excerpt"].lower()
    assert aide.get(f"/patients/{patient_id}/summary").status_code == 403  # the schedule only


def test_a_summary_with_no_flagged_lines_has_none(
    client: TestClient, provider: FakeProvider, llm: FakeLLM
):
    patient_id = owner(client, provider)
    llm.queue_extraction(patient1_profile())
    upload(client, patient_id)
    extraction = client.get(f"/patients/{patient_id}/extraction").json()
    client.put(f"/patients/{patient_id}/profile", json=decide_all(extraction))

    summary = client.get(f"/patients/{patient_id}/summary").json()

    assert summary["possible_missed_lines"] == []


def test_another_patients_lines_are_never_shown(
    client: TestClient,
    new_client: Callable[[], TestClient],
    provider: FakeProvider,
    llm: FakeLLM,
):
    patient_id, _ = upload_without_furosemide(client, provider, llm)
    stranger = new_client()
    owner(stranger, provider, sub="stranger", email="s@example.com")

    assert stranger.get(f"/patients/{patient_id}/extraction").status_code == 404
