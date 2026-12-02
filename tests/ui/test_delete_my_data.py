"""The "Delete my data" control: wording, the typed-word check and the call behind it (ADR-0062).

The existing UI tests do not drive NiceGUI pages (there is no page fixture and Playwright is not
allowed yet), so the dialog itself was checked by hand in the browser; what can be tested here is
the text, the checks and the backend call the dialog makes.
"""

import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest

from tests.ui.test_api_client import TOKEN, client_with
from ui.api_client import BackendUnavailable, NotSignedIn, PatientRef, Rejected
from ui.content import (
    DELETE_CONFIRM_WORD,
    DELETE_FILES_LEFT,
    MY_DATA_CANNOT_UNDO,
    MY_DATA_SIGN_IN_STAYS,
    MY_DATA_WILL_DELETE,
    SERVER_DOWN,
    delete_word_matches,
    deleted_message,
    owner_patient,
)

RESULT = {
    "patient_found": True,
    "rows_deleted": {"Document": 1, "Patient": 1},
    "conversations_forgotten": 2,
    "files_removed": True,
    "file_error": None,
    "blank_patient_created": True,
}


def run(client, method: str, *args):
    return asyncio.run(getattr(client, method)(*args))


# --- the typed word ---


@pytest.mark.parametrize("typed", ["DELETE", "delete", "Delete", " DELETE ", "\tdelete\n"])
def test_the_word_is_accepted_in_any_letter_case_with_spaces_around_it(typed):
    assert delete_word_matches(typed)


@pytest.mark.parametrize(
    "typed", ["del", "", "   ", None, "delete my data", "de lete", "DELETEE", "remove"]
)
def test_anything_else_does_not_unlock_the_delete_button(typed):
    assert not delete_word_matches(typed)


def test_the_word_the_person_is_asked_to_type_is_the_word_that_is_checked():
    assert DELETE_CONFIRM_WORD == "DELETE"
    assert delete_word_matches(DELETE_CONFIRM_WORD)


# --- the wording ---


def test_the_card_says_what_goes_that_it_cannot_be_undone_and_that_sign_in_stays():
    listed = " ".join(MY_DATA_WILL_DELETE).lower()

    for thing in ("papers", "confirmed", "answers", "search index", "aide"):
        assert thing in listed
    assert "cannot be undone" in MY_DATA_CANNOT_UNDO
    assert "signed in" in MY_DATA_SIGN_IN_STAYS


def test_after_a_clean_deletion_the_person_is_told_it_worked_and_nothing_more():
    message = deleted_message(files_removed=True)

    assert "deleted" in message
    assert DELETE_FILES_LEFT not in message


def test_if_some_files_remain_the_records_are_still_reported_deleted_plus_one_plain_sentence():
    message = deleted_message(files_removed=False)

    assert message.startswith(deleted_message(files_removed=True))
    assert message.endswith(DELETE_FILES_LEFT)
    assert "could not be removed" in message and "team has been told" in message
    # Never a raw error type.
    assert "Error" not in message and "files_removed" not in message


# --- only the patient gets the control ---


def test_a_patient_gets_the_control_for_their_own_patient():
    mine = PatientRef(id="own", role="OWNER")
    helped = PatientRef(id="theirs", role="AIDE")

    assert owner_patient([helped, mine]) == mine


def test_a_person_who_only_helps_as_an_aide_does_not_get_the_control():
    helped = SimpleNamespace(role="AIDE", id="theirs")

    assert owner_patient([helped]) is None
    assert owner_patient([]) is None


# --- the call ---


def test_deleting_sends_confirm_true_with_the_cookie_and_reads_the_result():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["method"] = request.method
        seen["path"] = request.url.path
        seen["query"] = dict(request.url.params)
        seen["cookie"] = request.headers.get("cookie")
        return httpx.Response(200, json=RESULT)

    outcome = run(client_with(handler), "delete_my_data", TOKEN, "p1")

    assert (seen["method"], seen["path"], seen["query"]) == (
        "DELETE",
        "/patients/p1",
        {"confirm": "true"},
    )
    assert TOKEN in seen["cookie"]
    assert outcome.files_removed and outcome.blank_patient_created
    assert outcome.rows_deleted == {"Document": 1, "Patient": 1}


def test_a_deletion_where_files_remain_is_reported_not_raised():
    body = {**RESULT, "files_removed": False, "file_error": "PermissionError"}

    outcome = run(
        client_with(lambda request: httpx.Response(200, json=body)), "delete_my_data", TOKEN, "p1"
    )

    assert outcome.files_removed is False
    assert deleted_message(outcome.files_removed).endswith(DELETE_FILES_LEFT)


@pytest.mark.parametrize(
    ("status", "detail"),
    [
        (400, "This permanently deletes everything. Repeat with confirm."),
        (403, "Only the patient can do this."),
        (404, "Patient not found."),
    ],
)
def test_a_refusal_is_the_backends_own_sentence_and_nothing_is_reported_deleted(status, detail):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, content=json.dumps({"detail": detail}))

    with pytest.raises(Rejected, match=detail):
        run(client_with(handler), "delete_my_data", TOKEN, "p1")


def test_a_refusal_with_no_sentence_gets_a_generic_one():
    with pytest.raises(Rejected, match="Something went wrong"):
        run(
            client_with(lambda request: httpx.Response(403, text="nope")),
            "delete_my_data",
            TOKEN,
            "p1",
        )


@pytest.mark.parametrize("status", [500, 502, 503])
def test_a_server_error_is_unavailable_not_a_success(status):
    with pytest.raises(BackendUnavailable):
        run(client_with(lambda request: httpx.Response(status)), "delete_my_data", TOKEN, "p1")


def test_a_server_that_is_down_is_unavailable():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    with pytest.raises(BackendUnavailable):
        run(client_with(handler), "delete_my_data", TOKEN, "p1")


def test_an_unreadable_success_is_unavailable_so_the_person_is_not_told_it_worked():
    with pytest.raises(BackendUnavailable):
        run(
            client_with(lambda request: httpx.Response(200, text="<html>")),
            "delete_my_data",
            TOKEN,
            "p1",
        )


@pytest.mark.parametrize("token", [None, "", "short"])
def test_without_a_valid_session_the_backend_is_not_called(token):
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("the backend should not be called")

    with pytest.raises(NotSignedIn):
        run(client_with(handler), "delete_my_data", token, "p1")


def test_a_401_means_not_signed_in():
    with pytest.raises(NotSignedIn):
        run(client_with(lambda request: httpx.Response(401)), "delete_my_data", TOKEN, "p1")


def test_the_server_down_sentence_is_the_one_the_people_page_uses():
    from ui.pages import access

    assert (
        access.SERVER_DOWN
        == SERVER_DOWN
        == "AfterCare can't reach its server right now. Please try again."
    )
