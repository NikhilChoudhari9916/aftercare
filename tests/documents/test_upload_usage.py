"""The model call that reads an upload is counted for that patient (ADR-0055)."""

from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.models import LLMUsage
from tests.auth.helpers import FakeProvider
from tests.documents.test_upload_api import owner, upload
from tests.fakes import FakeLLM
from tests.samples import patient1_profile


def test_reading_an_upload_counts_one_extraction_for_the_owner(
    client: TestClient, provider: FakeProvider, llm: FakeLLM, db: Session
):
    patient_id = owner(client, provider)
    llm.queue_extraction(patient1_profile())

    assert upload(client, patient_id).status_code == 202

    db.expire_all()
    found = db.exec(select(LLMUsage)).all()
    assert [(row.purpose, row.patient_id) for row in found] == [("upload_extract", patient_id)]
    assert found[0].user_id is not None
    assert found[0].model == "claude-sonnet-5-5"
