"""The screens for aides: text, helpers and the calls behind them (ADR-0060)."""

import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest

from tests.ui.test_api_client import TOKEN, client_with
from ui.api_client import (
    AccessList,
    AlertChoice,
    BackendUnavailable,
    NotSignedIn,
    PatientRef,
    Rejected,
)
from ui.content import (
    ACCESS_LEAD,
    ALERTS_EXPLAINER,
    INVITE_HOW,
    aide_banner,
    alerts_summary,
    expires_note,
    helps_with,
    pending_invite_text,
)

# --- text and small helpers ---


def test_the_aide_banner_names_whose_schedule_it_is_and_says_it_cannot_be_changed():
    assert aide_banner("Olivia Owner") == (
        "You are viewing Olivia Owner's schedule as an aide. You can see it, but not change it."
    )
    assert "this person's schedule" in aide_banner("")


def test_the_invitation_says_who_invited_you_and_nothing_about_their_health():
    text = pending_invite_text("Olivia Owner")

    assert text == "Olivia Owner invited you to see their medicine schedule as an aide."


@pytest.mark.parametrize(
    ("tier1", "tier2", "expected"),
    [
        (False, False, "No alerts"),
        (True, False, "Emergencies only"),
        (True, True, "Emergencies and care team questions"),
        (False, True, "Care team questions only"),
    ],
)
def test_the_alert_choice_is_summed_up_in_words(tier1, tier2, expected):
    assert alerts_summary(tier1, tier2) == expected


def test_an_expiry_reads_as_a_short_date_and_a_bad_one_as_nothing():
    assert expires_note("2026-12-07T10:30:00+00:00") == "Expires Dec 7"
    assert expires_note("not a date") == ""


def test_only_the_patients_someone_helps_as_an_aide_are_listed():
    mine = SimpleNamespace(role="OWNER", id="own")
    helped = SimpleNamespace(role="AIDE", id="theirs")

    assert helps_with([mine, helped]) == [helped]
    assert helps_with([mine]) == []


def test_the_explanations_promise_no_health_details_and_say_what_an_aide_cannot_see():
    assert "no health details" in ALERTS_EXPLAINER
    assert "nothing else" in ACCESS_LEAD and "papers" in ACCESS_LEAD
    assert "does not email the invitation" in INVITE_HOW


# --- the calls ---


def run(client, method: str, *args, **kwargs):
    return asyncio.run(getattr(client, method)(*args, **kwargs))


def test_the_access_list_is_read_from_the_backend():
    body = {
        "aides": [
            {
                "user_id": "u1",
                "email": "aide@example.com",
                "display_name": "Alan Aide",
                "since": "2026-11-30T00:00:00Z",
                "alerts": {"tier1": True, "tier2": False},
            }
        ],
        "invites": [
            {
                "id": "i1",
                "email": "wait@example.com",
                "created_at": "2026-11-30T00:00:00Z",
                "expires_at": "2026-12-07T00:00:00Z",
            }
        ],
    }
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["method"], seen["path"] = request.method, request.url.path
        return httpx.Response(200, json=body)

    access = run(client_with(handler), "get_access", TOKEN, "p1")

    assert isinstance(access, AccessList)
    assert (seen["method"], seen["path"]) == ("GET", "/patients/p1/access")
    assert access.aides[0].alerts == AlertChoice(tier1=True, tier2=False)
    assert access.invites[0].email == "wait@example.com"


def test_inviting_sends_the_email_and_other_changes_use_the_right_routes():
    seen: list[tuple[str, str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else None
        seen.append((request.method, request.url.path, body))
        if request.method == "POST" and request.url.path.endswith("/invites"):
            return httpx.Response(201, json={})
        if request.method == "DELETE":
            return httpx.Response(204)
        if request.url.path.endswith("/test-alert"):
            return httpx.Response(200, json={"sent": True})
        return httpx.Response(200, json={})

    client = client_with(handler)
    run(client, "invite_aide", TOKEN, "p1", "aide@example.com")
    run(client, "cancel_invite", TOKEN, "p1", "i1")
    run(client, "revoke_aide", TOKEN, "p1", "u1")
    run(client, "set_alerts", TOKEN, "p1", "u1", AlertChoice(tier1=True, tier2=True))
    sent = run(client, "test_alert", TOKEN, "p1", "u1")

    assert sent is True
    assert seen == [
        ("POST", "/patients/p1/invites", {"email": "aide@example.com"}),
        ("DELETE", "/patients/p1/invites/i1", None),
        ("DELETE", "/patients/p1/access/u1", None),
        ("PUT", "/patients/p1/access/u1/alerts", {"tier1": True, "tier2": True}),
        ("POST", "/patients/p1/access/u1/test-alert", None),
    ]


@pytest.mark.parametrize("status", [403, 404, 409, 422, 429])
def test_a_refusal_becomes_the_backends_own_sentence(status):
    client = client_with(
        lambda r: httpx.Response(status, json={"detail": "That person already has access."})
    )

    with pytest.raises(Rejected, match="already has access"):
        run(client, "invite_aide", TOKEN, "p1", "aide@example.com")


def test_a_missing_session_and_a_down_backend_are_handled():
    with pytest.raises(NotSignedIn):
        run(client_with(lambda r: httpx.Response(401)), "revoke_aide", TOKEN, "p1", "u1")
    with pytest.raises(BackendUnavailable):
        run(client_with(lambda r: httpx.Response(500)), "revoke_aide", TOKEN, "p1", "u1")


def test_pending_invitations_and_accepting_one():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            item = {"id": "i1", "invited_by": "Olivia Owner", "expires_at": "2026-12-07T00:00:00Z"}
            return httpx.Response(200, json=[item])
        return httpx.Response(200, json={"patient_id": "p9", "role": "AIDE"})

    client = client_with(handler)

    (pending,) = run(client, "pending_invites", TOKEN)
    patient_id = run(client, "accept_invite", TOKEN, "i1")

    assert (pending.id, pending.invited_by) == ("i1", "Olivia Owner")
    assert patient_id == "p9"


def test_the_signed_in_person_knows_whose_patient_they_help():
    me = PatientRef.model_validate({"id": "p1", "role": "AIDE", "owner_name": "Olivia Owner"})

    assert (me.role, me.owner_name) == ("AIDE", "Olivia Owner")
    assert PatientRef.model_validate({"id": "p2", "role": "OWNER"}).owner_name == ""
