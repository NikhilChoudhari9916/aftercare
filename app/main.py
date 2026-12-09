import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from sqlmodel import Session
from starlette.middleware.sessions import SessionMiddleware

from app.agents.plan import warn_if_orchestrator_cannot_run
from app.auth.dependencies import check_origin
from app.auth.invites import router as invites_router
from app.auth.routes import router as auth_router
from app.config import get_settings
from app.db import get_engine, init_db
from app.documents.routes import router as documents_router
from app.jobs.cleanup import PeriodicCleanup, run_cleanup
from app.jobs.cleanup_routes import router as cleanup_router
from app.jobs.runner import ThreadJobRunner, mark_interrupted_jobs
from app.memory.routes import router as memory_router
from app.qa.factory import warm_embedder
from app.qa.routes import router as qa_router
from app.summary.routes import router as summary_router
from app.trace_middleware import TraceMiddleware

LOGIN_COOKIE_NAME = "aftercare_login"
LOGIN_COOKIE_SECONDS = 600


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    engine = get_engine()
    init_db(engine)
    with Session(engine) as db:
        mark_interrupted_jobs(db)  # work from before a restart is gone, so say so (ADR-0034)
    settings = get_settings()
    warn_if_orchestrator_cannot_run(settings)
    runner = ThreadJobRunner(settings.job_workers, settings.job_queue_limit)
    app.state.job_runner = runner
    warm_embedder(settings)  # in the background, so the first question does not wait for it
    cleanup = None
    if settings.cleanup_interval_hours > 0:  # off by default (ADR-0062)
        cleanup = PeriodicCleanup(
            lambda: run_cleanup(settings), settings.cleanup_interval_hours * 3600
        )
        cleanup.start()
    yield
    if cleanup is not None:
        cleanup.stop()
    runner.shutdown()


def create_app() -> FastAPI:
    settings = get_settings()  # a bad configuration stops the app before it serves anything
    app = FastAPI(title="AfterCare", lifespan=lifespan, dependencies=[Depends(check_origin)])

    # Holds only the short Google login handshake (state, nonce, PKCE), never the real session.
    # In development a missing secret becomes a random per-process one, so a restart during
    # a login attempt just means signing in again.
    app.add_middleware(
        SessionMiddleware,
        secret_key=settings.login_state_secret or secrets.token_urlsafe(32),
        session_cookie=LOGIN_COOKIE_NAME,
        max_age=LOGIN_COOKIE_SECONDS,
        same_site="lax",
        https_only=settings.cookies_secure,
    )
    # Outermost, so every request gets an ID and a trace row (ADR-0064).
    app.add_middleware(TraceMiddleware)
    app.state.trace_engine = get_engine()
    app.include_router(auth_router)
    app.include_router(invites_router)
    app.include_router(documents_router)
    app.include_router(cleanup_router)
    app.include_router(summary_router)
    app.include_router(qa_router)
    app.include_router(memory_router)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
