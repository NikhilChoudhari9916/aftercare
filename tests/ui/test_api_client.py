import asyncio
import re

import httpx
import pytest

from app.auth.session import COOKIE_NAME as BACKEND_COOKIE_NAME
from ui.api_client import (
    COOKIE_NAME,
    BackendClient,
    BackendUnavailable,
    NotSignedIn,
    Rejected,
)

TOKEN = "t" * 43
ME = {
    "user": {"id": "u1", "email": "ada@example.com", "display_name": "Ada Lovelace"},
    "patients": [{"id": "p1", "role": "OWNER"}],
}


def client_with(handler) -> BackendClient:
    return BackendClient("http://backend.test", transport=httpx.MockTransport(handler))


def ask(client: BackendClient, token):
    return asyncio.run(client.me(token))


def test_the_cookie_name_matches_the_backend():
    assert COOKIE_NAME == BACKEND_COOKIE_NAME


def test_a_signed_in_user_comes_back_and_the_cookie_is_forwarded():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["cookie"] = request.headers.get("cookie")
        return httpx.Response(200, json=ME)

    me = ask(client_with(handler), TOKEN)

    assert me.user.display_name == "Ada Lovelace"
    assert [(p.id, p.role) for p in me.patients] == [("p1", "OWNER")]
    assert seen["url"] == "http://backend.test/me"
    assert seen["cookie"] == f"{COOKIE_NAME}={TOKEN}"


def test_a_401_means_nobody_is_signed_in():
    assert ask(client_with(lambda request: httpx.Response(401)), TOKEN) is None


@pytest.mark.parametrize(
    "token", [None, "", "short", "has space " + "x" * 30, "bad;cookie" + "x" * 30]
)
def test_a_missing_or_odd_token_is_signed_out_without_calling_the_backend(token):
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("the backend should not be called")

    assert ask(client_with(handler), token) is None


def test_a_backend_that_is_down_is_reported_not_treated_as_signed_out():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    with pytest.raises(BackendUnavailable):
        ask(client_with(handler), TOKEN)


@pytest.mark.parametrize("status", [500, 503, 403, 404])
def test_an_unexpected_status_is_reported(status):
    with pytest.raises(BackendUnavailable):
        ask(client_with(lambda request: httpx.Response(status)), TOKEN)


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, text="<html>not json</html>"),
        httpx.Response(200, json={"unexpected": "shape"}),
    ],
)
def test_an_unexpected_body_is_reported(response):
    with pytest.raises(BackendUnavailable):
        ask(client_with(lambda request: response), TOKEN)


DRAFT = {
    "version_id": "v1",
    "version": 1,
    "status": "DRAFT",
    "discharge_date": "2026-10-12",
    "injection_flags": [{"page": 2, "kind": "ignore_rules", "excerpt": "ignore rules"}],
    "items": [
        {
            "id": "i1",
            "section": "medicines",
            "position": 0,
            "data": {"name_as_written": "furosemide", "source_page": 1},
            "quote_status": "verified",
            "confirmed": False,
        }
    ],
}


def run(coro):
    return asyncio.run(coro)


def test_an_upload_sends_the_file_and_patient_with_the_cookie_and_returns_the_job():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["cookie"] = request.headers.get("cookie")
        seen["body"] = request.content
        seen["path"] = request.url.path
        return httpx.Response(202, json={"job_id": "j1", "document_id": "d1"})

    result = run(
        client_with(handler).upload_document(TOKEN, "patient-1", "papers.pdf", b"%PDF-data")
    )

    assert (result.job_id, result.document_id) == ("j1", "d1")
    assert seen["path"] == "/documents"
    assert seen["cookie"] == f"{COOKIE_NAME}={TOKEN}"
    assert b"patient-1" in seen["body"] and b"%PDF-data" in seen["body"]


@pytest.mark.parametrize(
    ("status", "body", "message"),
    [
        (
            422,
            {"detail": {"code": "not_a_pdf", "message": "That file isn't a PDF."}},
            "That file isn't a PDF.",
        ),
        (503, {"detail": "AI service is not set up."}, "AI service is not set up."),
        (404, {"detail": "Not found"}, "Not found"),
        (422, {"detail": [{"loc": ["x"]}]}, "Something went wrong. Please try again."),
    ],
)
def test_a_refused_upload_becomes_a_plain_sentence(status, body, message):
    client = client_with(lambda request: httpx.Response(status, json=body))
    with pytest.raises(Rejected) as error:
        run(client.upload_document(TOKEN, "p1", "a.pdf", b"x"))
    assert str(error.value) == message


def test_a_refusal_that_is_not_json_still_gets_a_plain_sentence():
    client = client_with(lambda request: httpx.Response(422, text="oops"))
    with pytest.raises(Rejected, match="Something went wrong"):
        run(client.upload_document(TOKEN, "p1", "a.pdf", b"x"))


def test_a_missing_or_malformed_token_means_not_signed_in_without_calling_the_backend():
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("the backend must not be called")

    client = client_with(handler)
    for token in (None, "", "short"):
        with pytest.raises(NotSignedIn):
            run(client.get_job(token, "j1"))


@pytest.mark.parametrize("call", ["job", "draft", "upload", "confirm"])
def test_a_401_from_the_backend_means_not_signed_in(call):
    client = client_with(lambda request: httpx.Response(401, json={"detail": "Not signed in"}))
    calls = {
        "job": lambda: client.get_job(TOKEN, "j1"),
        "draft": lambda: client.get_draft(TOKEN, "p1"),
        "upload": lambda: client.upload_document(TOKEN, "p1", "a.pdf", b"x"),
        "confirm": lambda: client.confirm_profile(TOKEN, "p1", "v1", []),
    }
    with pytest.raises(NotSignedIn):
        run(calls[call]())


def test_job_progress_is_read():
    body = {"status": "RUNNING", "step": "extract", "error_code": None, "message": None}
    client = client_with(lambda request: httpx.Response(200, json=body))
    job = run(client.get_job(TOKEN, "j1"))
    assert (job.status, job.step) == ("RUNNING", "extract")


def test_the_draft_is_read_and_no_document_yet_is_none():
    ok = client_with(lambda request: httpx.Response(200, json=DRAFT))
    draft = run(ok.get_draft(TOKEN, "p1"))
    assert draft.version_id == "v1"
    assert [flag.page for flag in draft.injection_flags] == [2]
    assert draft.items[0].data["name_as_written"] == "furosemide"

    none_yet = client_with(lambda request: httpx.Response(404, json={"detail": "none"}))
    assert run(none_yet.get_draft(TOKEN, "p1")) is None


def test_confirming_sends_the_decisions_and_reads_the_result():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["method"], seen["path"] = request.method, request.url.path
        seen["json"] = request.read()
        return httpx.Response(200, json={**DRAFT, "status": "CONFIRMED"})

    decisions = [{"id": "i1", "action": "confirm"}]
    done = run(client_with(handler).confirm_profile(TOKEN, "p1", "v1", decisions))

    assert done.status == "CONFIRMED"
    assert (seen["method"], seen["path"]) == ("PUT", "/patients/p1/profile")
    assert b'"version_id":"v1"' in seen["json"].replace(b" ", b"")


@pytest.mark.parametrize("status", [404, 409, 422])
def test_a_refused_confirmation_becomes_a_plain_sentence(status):
    client = client_with(lambda request: httpx.Response(status, json={"detail": "Already done."}))
    with pytest.raises(Rejected, match="Already done."):
        run(client.confirm_profile(TOKEN, "p1", "v1", []))


def test_a_down_or_confusing_backend_is_unavailable_not_a_crash():
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route")

    with pytest.raises(BackendUnavailable):
        run(client_with(down).get_job(TOKEN, "j1"))
    with pytest.raises(BackendUnavailable):
        run(client_with(lambda r: httpx.Response(500)).get_draft(TOKEN, "p1"))
    with pytest.raises(BackendUnavailable):
        run(client_with(lambda r: httpx.Response(200, json={"nope": 1})).get_job(TOKEN, "j1"))
    with pytest.raises(BackendUnavailable):
        run(client_with(lambda r: httpx.Response(500)).upload_document(TOKEN, "p1", "a.pdf", b"x"))


SUMMARY = {
    "version": 1,
    "intro": "This is what your papers say.",
    "sections": [
        {
            "key": "medicines",
            "title": "Your medicines",
            "lines": [{"text": "Your papers list lisinopril.", "source_page": 1}],
        }
    ],
}
SCHEDULE = {
    "version": 1,
    "daily": [
        {
            "slot": "MORNING",
            "label": "Morning",
            "time": "08:00",
            "medicines": [
                {
                    "name": "lisinopril",
                    "other_names": [],
                    "dose": "10 mg",
                    "how_often": "once daily in the morning",
                    "status": "CONTINUED",
                    "end_date": None,
                    "source_page": 1,
                }
            ],
        }
    ],
    "needs_timing": [],
    "as_needed": [],
    "stopped": [],
    "follow_ups": [],
}


def test_the_summary_and_schedule_are_read_from_the_confirmed_profile():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        body = SUMMARY if request.url.path.endswith("/summary") else SCHEDULE
        return httpx.Response(200, json=body)

    client = client_with(handler)
    summary = asyncio.run(client.get_summary(TOKEN, "p1"))
    schedule = asyncio.run(client.get_schedule(TOKEN, "p1"))

    assert summary.sections[0].lines[0].source_page == 1
    assert schedule.daily[0].medicines[0].name == "lisinopril"
    assert seen == ["/patients/p1/summary", "/patients/p1/schedule"]


def test_the_summary_carries_one_card_for_each_medicine_and_the_confirmation_date():
    body = {
        **SUMMARY,
        "confirmed_at": "2026-11-22T09:30:00Z",
        "medicines": [
            {
                "name": "furosemide",
                "other_names": ["LASIX"],
                "dose": "40 mg",
                "how_often": "once daily in the morning",
                "status": "CHANGED",
                "as_needed": False,
                "note": "Previously 20 mg once daily.",
                "end_date": None,
                "source_page": 1,
            }
        ],
    }
    client = client_with(lambda request: httpx.Response(200, json=body))

    summary = asyncio.run(client.get_summary(TOKEN, "p1"))

    assert summary.confirmed_at == "2026-11-22T09:30:00Z"
    assert [m.name for m in summary.medicines] == ["furosemide"]
    assert summary.medicines[0].note == "Previously 20 mg once daily."


def test_an_older_summary_without_cards_still_reads():
    client = client_with(lambda request: httpx.Response(200, json=SUMMARY))

    summary = asyncio.run(client.get_summary(TOKEN, "p1"))

    assert summary.medicines == [] and summary.confirmed_at is None


def test_nothing_confirmed_yet_is_none_not_an_error():
    client = client_with(lambda request: httpx.Response(404, json={"detail": "Not confirmed"}))
    assert asyncio.run(client.get_summary(TOKEN, "p1")) is None
    assert asyncio.run(client.get_schedule(TOKEN, "p1")) is None


def test_a_missing_session_or_a_down_backend_is_handled_for_the_new_pages():
    with pytest.raises(NotSignedIn):
        asyncio.run(client_with(lambda r: httpx.Response(200)).get_summary(None, "p1"))
    with pytest.raises(NotSignedIn):
        asyncio.run(client_with(lambda r: httpx.Response(401)).get_schedule(TOKEN, "p1"))
    with pytest.raises(BackendUnavailable):
        asyncio.run(client_with(lambda r: httpx.Response(500)).get_schedule(TOKEN, "p1"))
    with pytest.raises(BackendUnavailable):
        asyncio.run(
            client_with(lambda r: httpx.Response(200, json={"x": 1})).get_summary(TOKEN, "p1")
        )


FLAGGED = [{"page": 1, "excerpt": "Take zolpidem 5 mg at night."}]


def test_the_draft_carries_the_flagged_lines_and_an_older_one_has_none():
    flagged = {**DRAFT, "possible_missed_lines": FLAGGED}

    draft = run(client_with(lambda r: httpx.Response(200, json=flagged)).get_draft(TOKEN, "p1"))
    older = run(client_with(lambda r: httpx.Response(200, json=DRAFT)).get_draft(TOKEN, "p1"))

    assert [(line.page, line.excerpt) for line in draft.possible_missed_lines] == [
        (1, "Take zolpidem 5 mg at night.")
    ]
    assert older.possible_missed_lines == []


def test_the_summary_carries_the_flagged_lines_and_an_older_one_has_none():
    flagged = {**SUMMARY, "possible_missed_lines": FLAGGED}

    summary = run(client_with(lambda r: httpx.Response(200, json=flagged)).get_summary(TOKEN, "p1"))
    older = run(client_with(lambda r: httpx.Response(200, json=SUMMARY)).get_summary(TOKEN, "p1"))

    assert summary.possible_missed_lines[0].excerpt == "Take zolpidem 5 mg at night."
    assert older.possible_missed_lines == []


def test_confirming_says_whether_the_patient_looked_at_the_flagged_lines():
    bodies = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(request.read().replace(b" ", b""))
        return httpx.Response(200, json={**DRAFT, "status": "CONFIRMED"})

    client = client_with(handler)
    run(client.confirm_profile(TOKEN, "p1", "v1", []))
    run(client.confirm_profile(TOKEN, "p1", "v1", [], acknowledged_missed_lines=True))

    assert b'"acknowledged_missed_lines":false' in bodies[0]
    assert b'"acknowledged_missed_lines":true' in bodies[1]


@pytest.mark.parametrize("available", [True, False])
def test_google_readiness_needs_no_cookie_and_sends_no_credentials(available):
    def handler(request):
        assert request.url.path == "/auth/options"
        assert "cookie" not in request.headers
        return httpx.Response(200, json={"google_available": available})

    assert asyncio.run(client_with(handler).google_available()) is available


@pytest.mark.parametrize("body", [{}, {"google_available": "false"}, []])
def test_malformed_readiness_is_reported_as_unavailable(body):
    with pytest.raises(BackendUnavailable):
        asyncio.run(client_with(lambda request: httpx.Response(200, json=body)).google_available())


def test_every_backend_call_sends_a_fresh_request_id():
    # One ID per call ties the UI request to the backend's trace (ADR-0064).
    seen: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers.get("X-Request-ID"))
        if request.url.path == "/auth/options":
            return httpx.Response(200, json={"google_available": False})
        return httpx.Response(200, json=ME)

    client = client_with(handler)
    ask(client, TOKEN)
    ask(client, TOKEN)
    asyncio.run(client.google_available())

    assert len(seen) == 3
    assert all(value and re.fullmatch(r"[0-9a-f]{32}", value) for value in seen)
    assert len(set(seen)) == 3


def test_one_shared_connection_never_carries_one_persons_cookie_to_another():
    # The client is shared by every visitor of the UI process, so it must keep no cookies, even
    # when the backend answers with a Set-Cookie header.
    other = "o" * 43
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers.get("cookie"))
        return httpx.Response(
            200, json=ME, headers={"set-cookie": f"{COOKIE_NAME}={TOKEN}; Path=/"}
        )

    client = client_with(handler)

    async def two_people() -> None:
        await client.me(TOKEN)
        await client.me(other)
        await client.me(TOKEN)

    asyncio.run(two_people())

    assert seen == [f"{COOKIE_NAME}={TOKEN}", f"{COOKIE_NAME}={other}", f"{COOKIE_NAME}={TOKEN}"]
    assert len(client._http.cookies) == 0


def test_the_connection_pool_is_reused_within_one_event_loop():
    client = client_with(lambda request: httpx.Response(200, json=ME))

    async def twice() -> tuple:
        await client.me(TOKEN)
        first = client._http
        await client.me(TOKEN)
        return first, client._http

    first, second = asyncio.run(twice())

    assert first is second


def test_a_new_event_loop_gets_its_own_connection_pool():
    client = client_with(lambda request: httpx.Response(200, json=ME))
    asyncio.run(client.me(TOKEN))
    first = client._http

    asyncio.run(client.me(TOKEN))

    assert client._http is not first
