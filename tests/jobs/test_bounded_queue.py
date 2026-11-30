"""The upload line has a limit, and a full line is refused politely (ADR-0058)."""

import threading

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.documents.deps import get_job_runner
from app.jobs.messages import friendly_error
from app.jobs.runner import QueueFull, ThreadJobRunner
from app.models import Document, Job, JobStatus
from tests.auth.helpers import FakeProvider, count
from tests.documents.test_upload_api import decide_all, owner, upload
from tests.fakes import FakeLLM
from tests.samples import patient1_profile

BUSY = friendly_error("busy")


# --- the runner ---


def test_a_full_line_refuses_more_work_until_a_place_is_free():
    release = threading.Event()
    started = threading.Event()
    runner = ThreadJobRunner(max_workers=1, max_queued=1)

    def hold() -> None:
        started.set()
        release.wait(timeout=5)

    runner.submit(hold)  # running
    assert started.wait(timeout=5)
    runner.submit(lambda: None)  # waiting: the one place in line
    assert runner.has_room() is False
    with pytest.raises(QueueFull):
        runner.submit(lambda: None)

    release.set()
    finished = threading.Event()
    deadline_hit = threading.Event()

    def poll() -> None:
        # a place frees as soon as the waiting job has run
        while not runner.has_room():
            if deadline_hit.wait(timeout=0.01):
                return
        finished.set()

    thread = threading.Thread(target=poll)
    thread.start()
    assert finished.wait(timeout=5)
    deadline_hit.set()
    thread.join()
    runner.submit(lambda: None)  # accepted again
    runner.shutdown()


def test_a_place_is_freed_even_when_the_work_fails():
    done = threading.Event()
    runner = ThreadJobRunner(max_workers=1, max_queued=0)

    def explode() -> None:
        try:
            raise RuntimeError("boom")
        finally:
            done.set()

    runner.submit(explode)
    assert done.wait(timeout=5)
    for _ in range(500):
        if runner.has_room():
            break
        threading.Event().wait(0.01)

    assert runner.has_room() is True
    runner.shutdown()


def test_without_a_limit_the_line_never_fills():
    runner = ThreadJobRunner(max_workers=1)

    assert runner.has_room() is True
    runner.shutdown()


# --- the upload route ---


class FullRunner:
    """A runner whose line is full from the start."""

    def has_room(self) -> bool:
        return False

    def submit(self, work) -> None:
        raise AssertionError("nothing should be submitted to a full line")


class RacedRunner:
    """Looks free, then someone else takes the last place before the submit."""

    def has_room(self) -> bool:
        return True

    def submit(self, work) -> None:
        raise QueueFull


def test_a_full_line_is_refused_before_anything_is_saved_or_read(
    app: FastAPI, client: TestClient, provider: FakeProvider, llm: FakeLLM, db: Session
):
    patient_id = owner(client, provider)
    app.dependency_overrides[get_job_runner] = lambda: FullRunner()

    response = upload(client, patient_id)

    assert response.status_code == 503
    assert response.json()["detail"] == BUSY
    assert count(db, Document) == 0 and count(db, Job) == 0
    assert llm.calls == []


def test_a_place_taken_in_the_meantime_fails_the_job_and_says_so_plainly(
    app: FastAPI, client: TestClient, provider: FakeProvider, db: Session
):
    patient_id = owner(client, provider)
    app.dependency_overrides[get_job_runner] = lambda: RacedRunner()

    response = upload(client, patient_id)

    assert response.status_code == 503
    assert response.json()["detail"] == BUSY
    db.expire_all()
    job = db.exec(select(Job)).one()
    assert (job.status, job.error_code) == (JobStatus.FAILED, "busy")


def test_confirming_still_works_when_the_line_is_too_full_for_the_index_warm_up(
    app: FastAPI, client: TestClient, provider: FakeProvider, llm: FakeLLM
):
    patient_id = owner(client, provider)
    llm.queue_extraction(patient1_profile())
    assert upload(client, patient_id).status_code == 202
    extraction = client.get(f"/patients/{patient_id}/extraction").json()
    app.dependency_overrides[get_job_runner] = lambda: RacedRunner()

    response = client.put(f"/patients/{patient_id}/profile", json=decide_all(extraction))

    assert response.status_code == 200  # the warm-up is only a head start


def test_the_busy_message_is_plain_and_has_no_number():
    assert BUSY == "AfterCare is busy reading other papers. Please try again in a few minutes."
