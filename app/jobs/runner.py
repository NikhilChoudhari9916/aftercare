import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Protocol

from sqlmodel import Session, select

from app.models import Job, JobStatus, utc_now


class QueueFull(Exception):
    """Too many jobs are waiting. The caller should say so plainly and let the patient retry."""


class JobRunner(Protocol):
    def has_room(self) -> bool: ...

    def submit(self, work: Callable[[], None]) -> None: ...


class ThreadJobRunner:
    """A small in-process worker pool (ADR-0034). Jobs live only as long as the process."""

    def __init__(self, max_workers: int, max_queued: int | None = None) -> None:
        self._pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="job")
        # Running plus waiting. None keeps the old behaviour, an unbounded line.
        self._slots = (
            None if max_queued is None else threading.BoundedSemaphore(max_workers + max_queued)
        )

    def has_room(self) -> bool:
        """A quick look, so a full line is refused before anything is saved. Not a reservation."""
        if self._slots is None:
            return True
        if self._slots.acquire(blocking=False):
            self._slots.release()
            return True
        return False

    def submit(self, work: Callable[[], None]) -> None:
        if self._slots is None:
            self._pool.submit(work)
            return
        if not self._slots.acquire(blocking=False):
            raise QueueFull
        slots = self._slots

        def run() -> None:
            try:
                work()
            finally:
                slots.release()

        self._pool.submit(run)

    def shutdown(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)


class InlineJobRunner:
    """Runs the work right away. For tests, so they stay fast and deterministic."""

    def has_room(self) -> bool:
        return True

    def submit(self, work: Callable[[], None]) -> None:
        work()


def mark_interrupted_jobs(db: Session) -> int:
    """After a restart, work that was queued or running is gone. Say so instead of waiting."""
    jobs = db.exec(select(Job).where(Job.status.in_([JobStatus.QUEUED, JobStatus.RUNNING]))).all()
    for job in jobs:
        job.status = JobStatus.FAILED
        job.error_code = "interrupted"
        job.finished_at = utc_now()
        db.add(job)
    db.commit()
    return len(jobs)
