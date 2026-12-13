import asyncio
import re
from http.cookiejar import CookieJar, DefaultCookiePolicy
from typing import Any
from uuid import uuid4

import httpx
from pydantic import BaseModel

# Must match app/auth/session.py (a test checks it). ui/ never imports from app/.
COOKIE_NAME = "aftercare_session"

# What a real session token looks like; anything else is treated as "not signed in".
TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9_-]{20,128}$")


class BackendUnavailable(Exception):
    """The backend did not answer, or answered with something unexpected."""


class UserInfo(BaseModel):
    id: str
    email: str
    display_name: str


class PatientRef(BaseModel):
    id: str
    role: str
    owner_name: str = ""


class Me(BaseModel):
    user: UserInfo
    patients: list[PatientRef]
    diet_agent: bool = False  # whether Ask can answer "what should I eat?" (ADR-0073)


class NotSignedIn(Exception):
    """No valid session: the page should send the person to sign in."""


class Rejected(Exception):
    """The backend refused the request. The message is already plain language."""


class AlertChoice(BaseModel):
    tier1: bool = False  # a possible emergency
    tier2: bool = False  # needs the care team soon


class Aide(BaseModel):
    user_id: str
    email: str
    display_name: str
    alerts: AlertChoice = AlertChoice()


class OpenInvite(BaseModel):
    id: str
    email: str
    expires_at: str


class AccessList(BaseModel):
    aides: list[Aide] = []
    invites: list[OpenInvite] = []


class PendingInvite(BaseModel):
    id: str
    invited_by: str
    expires_at: str


class UploadResult(BaseModel):
    job_id: str
    document_id: str


class JobInfo(BaseModel):
    status: str
    step: str | None
    error_code: str | None
    message: str | None


class DraftItem(BaseModel):
    id: str
    section: str
    data: dict[str, Any]
    quote_status: str
    confirmed: bool
    course: str | None = None  # "ended" or "needs_last_day" (medicines only)
    course_days: int | None = None  # the course's length when it has no last day (ADR-0078)
    instruction_quote: str | None = None


class InjectionFlag(BaseModel):
    page: int
    kind: str
    excerpt: str = ""


class MissedLine(BaseModel):
    page: int
    excerpt: str


class Draft(BaseModel):
    review_notices: list[str] = []
    possible_missed_lines: list[MissedLine] = []
    version_id: str
    status: str
    discharge_date: str | None
    injection_flags: list[InjectionFlag]
    items: list[DraftItem]


GENERIC_REJECTION = "Something went wrong. Please try again."
UPLOAD_TIMEOUT_SECONDS = 60.0
ASK_TIMEOUT_SECONDS = 90.0  # a question may use a few tool calls, one model call each


class SummaryLine(BaseModel):
    text: str
    source_page: int | None = None


class SummarySection(BaseModel):
    key: str
    title: str
    lines: list[SummaryLine]


class SummaryMedicine(BaseModel):
    name: str
    other_names: list[str]
    dose: str | None
    how_often: str
    status: str
    as_needed: bool
    note: str | None
    end_date: str | None
    course: str | None = None
    source_page: int | None
    instruction_quote: str | None = None


class PaperMedicinePurpose(BaseModel):
    name: str
    quote: str | None
    page: int


class AbbreviationNote(BaseModel):
    term: str
    meaning: str
    source: str
    url: str
    page: int
    quote: str


class Summary(BaseModel):
    version: int
    intro: str
    sections: list[SummarySection]
    medicines: list[SummaryMedicine] = []
    medicine_purposes: list[PaperMedicinePurpose] = []
    abbreviation_notes: list[AbbreviationNote] = []
    confirmed_at: str | None = None
    possible_missed_lines: list[MissedLine] = []


class MedicineLine(BaseModel):
    name: str
    other_names: list[str]
    dose: str | None
    how_often: str
    instruction_quote: str | None = None
    timing_note: str | None = None
    status: str
    end_date: str | None
    source_page: int
    item_id: str = ""
    times: list[str] = []
    suggested_times: list[str] = []
    times_needed: int | None = None
    chosen: bool = False


class DoseTime(BaseModel):
    slot: str
    label: str
    time: str
    medicines: list[MedicineLine]


class FollowUpLine(BaseModel):
    item_id: str = ""
    what: str
    when: str
    with_whom: str | None
    kind: str = "no_date"  # booked_time, date_only, window, or no_date (what the papers gave)
    review_note: str | None = None
    papers_date: str | None = None
    papers_time: str | None = None
    status: str | None = None  # BOOKED or NOT_BOOKED once the patient has saved a plan
    date: str | None
    time: str | None
    call_on: str | None = None
    chosen: bool = False
    in_calendar: bool
    source_page: int


class Schedule(BaseModel):
    review_notices: list[str] = []
    edit_notes: list[str] = []  # the patient's own changes, in plain words (ADR-0075)
    version: int
    daily: list[DoseTime]
    needs_timing: list[MedicineLine]
    plan_medicines: list[MedicineLine] = []
    as_needed: list[MedicineLine]
    stopped: list[MedicineLine]
    paused: list[MedicineLine] = []
    finished: list[MedicineLine] = []
    needs_last_day: list[MedicineLine] = []
    follow_ups: list[FollowUpLine]


class Citation(BaseModel):
    id: str
    kind: str  # "paper", "label", "term", "schedule", "guidance" or "web"
    page: int | None = None
    label: str  # the words the little tag shows, such as "From your papers, page 1"
    url: str | None = None  # an official health page's link (kind "web")


class Evidence(BaseModel):
    id: str
    page: int
    text: str  # the patient's own words from the papers, shown under the answer


class Answer(BaseModel):
    answer: str  # with [D1] style tags still in it; ui/content.py turns them into labels
    followups: list[str] = []
    citations: list[Citation] = []
    evidence: list[Evidence] = []
    tier: int
    outcome: str
    agents: list[str] = []  # the steps that answered, in plain words, written by the backend


def _rejection_message(response: httpx.Response) -> str:
    """The backend's own plain-language sentence, or a generic one. Never a status code."""
    try:
        detail = response.json().get("detail")
    except ValueError:
        return GENERIC_REJECTION
    if isinstance(detail, dict):
        detail = detail.get("message")
    return detail if isinstance(detail, str) else GENERIC_REJECTION


class MemoryEntry(BaseModel):
    id: str
    profile_version_id: str
    kind: str
    occurred_at: str
    text: str
    medicine_item_id: str | None
    medicine_name: str | None
    dose_status: str | None
    safety_tier: int
    confirmed_at: str
    updated_at: str
    provenance: str


class EntryPreview(BaseModel):
    entry: dict[str, Any]
    medicine_name: str | None
    tier: int
    message: str
    preview_token: str


class PaperVisit(BaseModel):
    item_id: str
    text: str
    page: int
    display_text: str | None = None
    clarification: str | None = None


class ChosenVisit(BaseModel):
    item_id: str
    choice: dict[str, Any]
    provenance: str


class MedicineOption(BaseModel):
    item_id: str
    name: str


class VisitPrep(BaseModel):
    profile_version_id: str
    paper_visits: list[PaperVisit]
    visit_choices: list[ChosenVisit]
    symptoms: list[MemoryEntry]
    doses: list[MemoryEntry]
    questions: list[MemoryEntry]
    medicines: list[MedicineOption]
    review_notices: list[str]


async def _add_request_id(request: httpx.Request) -> None:
    """A new ID for every backend call, so the call can be found in the backend's trace (ADR-0064).
    Random and holding nothing about the person."""
    request.headers["X-Request-ID"] = uuid4().hex


REQUEST_ID_HOOKS = {"request": [_add_request_id]}


class BackendClient:
    """The only place in ui/ that talks to the backend (ADR-0003, ADR-0033)."""

    def __init__(
        self,
        base_url: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout: float = 5.0,
    ) -> None:
        self._base_url = base_url
        self._transport = transport
        self._timeout = timeout
        self._http: httpx.AsyncClient | None = None
        self._http_loop: asyncio.AbstractEventLoop | None = None

    def _client(self) -> httpx.AsyncClient:
        """One pooled connection client per event loop. A page that needs several answers then
        pays for one connection, not one per call (on Windows a new "localhost" connection
        costs about 0.7 s, enough to push a page past NiceGUI's 3-second limit).

        The client stores no cookies: every request carries the signed-in person's own session
        cookie in its header, so nothing the backend sends back can reach another person."""
        loop = asyncio.get_running_loop()
        if self._http is None or self._http.is_closed or self._http_loop is not loop:
            self._http = httpx.AsyncClient(
                base_url=self._base_url,
                transport=self._transport,
                timeout=self._timeout,
                event_hooks=REQUEST_ID_HOOKS,
                cookies=CookieJar(policy=DefaultCookiePolicy(allowed_domains=[])),
            )
            self._http_loop = loop
        return self._http

    async def google_available(self) -> bool:
        try:
            response = await self._client().get("/auth/options")
        except httpx.HTTPError as error:
            raise BackendUnavailable(type(error).__name__) from error
        if response.status_code != 200:
            raise BackendUnavailable(f"status {response.status_code}")
        try:
            value = response.json()["google_available"]
            if not isinstance(value, bool):
                raise ValueError("unexpected response")
            return value
        except (ValueError, KeyError, TypeError) as error:
            raise BackendUnavailable("unexpected response") from error

    async def me(self, session_token: str | None) -> Me | None:
        """Who is signed in? None means nobody. The UI keeps no auth state of its own."""
        if not session_token or not TOKEN_PATTERN.match(session_token):
            return None
        try:
            response = await self._client().get(
                "/me", headers={"Cookie": f"{COOKIE_NAME}={session_token}"}
            )
        except httpx.HTTPError as error:
            raise BackendUnavailable(type(error).__name__) from error

        if response.status_code == 401:
            return None
        if response.status_code != 200:
            raise BackendUnavailable(f"status {response.status_code}")
        try:
            return Me.model_validate(response.json())
        except ValueError as error:  # bad JSON or an unexpected shape
            raise BackendUnavailable("unexpected response") from error

    async def _send(
        self,
        method: str,
        path: str,
        session_token: str | None,
        *,
        timeout: float | None = None,
        **kwargs: Any,
    ) -> httpx.Response:
        if not session_token or not TOKEN_PATTERN.match(session_token):
            raise NotSignedIn
        try:
            response = await self._client().request(
                method,
                path,
                headers={"Cookie": f"{COOKIE_NAME}={session_token}"},
                timeout=timeout or self._timeout,
                **kwargs,
            )
        except httpx.HTTPError as error:
            raise BackendUnavailable(type(error).__name__) from error
        if response.status_code == 401:
            raise NotSignedIn
        return response

    @staticmethod
    def _parse[T: BaseModel](model: type[T], response: httpx.Response) -> T:
        try:
            return model.model_validate(response.json())
        except ValueError as error:
            raise BackendUnavailable("unexpected response") from error

    async def upload_document(
        self, session_token: str | None, patient_id: str, filename: str, data: bytes
    ) -> UploadResult:
        response = await self._send(
            "POST",
            "/documents",
            session_token,
            timeout=UPLOAD_TIMEOUT_SECONDS,
            data={"patient_id": patient_id},
            files={"file": (filename, data, "application/pdf")},
        )
        if response.status_code in (404, 422, 503):
            raise Rejected(_rejection_message(response))
        if response.status_code != 202:
            raise BackendUnavailable(f"status {response.status_code}")
        return self._parse(UploadResult, response)

    async def get_job(self, session_token: str | None, job_id: str) -> JobInfo:
        response = await self._send("GET", f"/jobs/{job_id}", session_token)
        if response.status_code != 200:
            raise BackendUnavailable(f"status {response.status_code}")
        return self._parse(JobInfo, response)

    async def get_draft(self, session_token: str | None, patient_id: str) -> Draft | None:
        """The latest reading of the patient's papers, or None if nothing was uploaded yet."""
        response = await self._send("GET", f"/patients/{patient_id}/extraction", session_token)
        if response.status_code == 404:
            return None
        if response.status_code != 200:
            raise BackendUnavailable(f"status {response.status_code}")
        return self._parse(Draft, response)

    async def confirm_profile(
        self,
        session_token: str | None,
        patient_id: str,
        version_id: str,
        decisions: list[dict[str, Any]],
        acknowledged_missed_lines: bool = False,
    ) -> Draft:
        response = await self._send(
            "PUT",
            f"/patients/{patient_id}/profile",
            session_token,
            json={
                "version_id": version_id,
                "items": decisions,
                "acknowledged_missed_lines": acknowledged_missed_lines,
            },
        )
        if response.status_code in (404, 409, 422):
            raise Rejected(_rejection_message(response))
        if response.status_code != 200:
            raise BackendUnavailable(f"status {response.status_code}")
        return self._parse(Draft, response)

    async def _get_confirmed[T: BaseModel](
        self, model: type[T], session_token: str | None, path: str
    ) -> T | None:
        """A page built from the confirmed profile, or None while nothing is confirmed yet."""
        response = await self._send("GET", path, session_token)
        if response.status_code == 404:
            return None
        if response.status_code != 200:
            raise BackendUnavailable(f"status {response.status_code}")
        return self._parse(model, response)

    async def get_summary(self, session_token: str | None, patient_id: str) -> Summary | None:
        return await self._get_confirmed(Summary, session_token, f"/patients/{patient_id}/summary")

    async def get_schedule(self, session_token: str | None, patient_id: str) -> Schedule | None:
        return await self._get_confirmed(
            Schedule, session_token, f"/patients/{patient_id}/schedule"
        )

    async def save_plan(
        self, session_token: str | None, patient_id: str, plan: dict[str, Any]
    ) -> Schedule:
        """Save the patient's reminder times and visit plans, all at once (ADR-0042)."""
        response = await self._send("PUT", f"/patients/{patient_id}/plan", session_token, json=plan)
        if response.status_code in (403, 404, 422):
            raise Rejected(_rejection_message(response))
        if response.status_code != 200:
            raise BackendUnavailable(f"status {response.status_code}")
        return self._parse(Schedule, response)

    async def get_access(self, session_token: str | None, patient_id: str) -> AccessList:
        """Who can help this patient, and who has been invited (owner only)."""
        response = await self._send("GET", f"/patients/{patient_id}/access", session_token)
        if response.status_code in (403, 404):
            raise Rejected(_rejection_message(response))
        if response.status_code != 200:
            raise BackendUnavailable(f"status {response.status_code}")
        return self._parse(AccessList, response)

    async def _change(
        self, method: str, path: str, session_token: str | None, ok: tuple[int, ...], **kwargs: Any
    ) -> httpx.Response:
        """A request that changes who has access. The backend's own sentence if it refuses."""
        response = await self._send(method, path, session_token, **kwargs)
        if response.status_code in (403, 404, 409, 422, 429):
            raise Rejected(_rejection_message(response))
        if response.status_code not in ok:
            raise BackendUnavailable(f"status {response.status_code}")
        return response

    async def invite_aide(self, session_token: str | None, patient_id: str, email: str) -> None:
        await self._change(
            "POST", f"/patients/{patient_id}/invites", session_token, (201,), json={"email": email}
        )

    async def cancel_invite(
        self, session_token: str | None, patient_id: str, invite_id: str
    ) -> None:
        path = f"/patients/{patient_id}/invites/{invite_id}"
        await self._change("DELETE", path, session_token, (204,))

    async def revoke_aide(self, session_token: str | None, patient_id: str, user_id: str) -> None:
        await self._change(
            "DELETE", f"/patients/{patient_id}/access/{user_id}", session_token, (204,)
        )

    async def set_alerts(
        self, session_token: str | None, patient_id: str, user_id: str, choice: AlertChoice
    ) -> None:
        await self._change(
            "PUT",
            f"/patients/{patient_id}/access/{user_id}/alerts",
            session_token,
            (200,),
            json=choice.model_dump(),
        )

    async def test_alert(self, session_token: str | None, patient_id: str, user_id: str) -> bool:
        """Send an aide a marked test email. True if it went, False if the mail server refused."""
        path = f"/patients/{patient_id}/access/{user_id}/test-alert"
        response = await self._change("POST", path, session_token, (200,))
        return bool(response.json().get("sent"))

    async def pending_invites(self, session_token: str | None) -> list[PendingInvite]:
        response = await self._send("GET", "/invites/pending", session_token)
        if response.status_code != 200:
            raise BackendUnavailable(f"status {response.status_code}")
        try:
            return [PendingInvite.model_validate(item) for item in response.json()]
        except ValueError as error:
            raise BackendUnavailable("unreadable invitations") from error

    async def accept_invite(self, session_token: str | None, invite_id: str) -> str:
        """Accept an invitation. Returns the ID of the patient the person now helps."""
        response = await self._change("POST", f"/invites/{invite_id}/accept", session_token, (200,))
        return str(response.json().get("patient_id", ""))

    async def read_reminder_time(
        self, session_token: str | None, patient_id: str, slot: str, text: str
    ) -> str | None:
        """A time such as "07:30" read from the patient's own words, or None (ADR-0057)."""
        response = await self._send(
            "POST",
            f"/patients/{patient_id}/reminder-time",
            session_token,
            json={"slot": slot, "text": text},
        )
        if response.status_code in (403, 404, 422, 503):
            raise Rejected(_rejection_message(response))
        if response.status_code != 200:
            raise BackendUnavailable(f"status {response.status_code}")
        return response.json().get("time")

    async def ask(
        self,
        session_token: str | None,
        patient_id: str,
        question: str,
        topic: str | None = None,
    ) -> Answer:
        """Ask one question about the confirmed papers. Owners and aides may both ask. `topic`
        is for one of the app's own fixed questions, such as "diet" (ADR-0073)."""
        body: dict[str, str] = {"question": question}
        if topic is not None:
            body["topic"] = topic
        response = await self._send(
            "POST",
            f"/patients/{patient_id}/ask",
            session_token,
            timeout=ASK_TIMEOUT_SECONDS,
            json=body,
        )
        if response.status_code in (403, 404, 422, 503):
            raise Rejected(_rejection_message(response))
        if response.status_code != 200:
            raise BackendUnavailable(f"status {response.status_code}")
        return self._parse(Answer, response)

    async def get_visit_prep(self, session_token: str | None, patient_id: str) -> VisitPrep | None:
        return await self._get_confirmed(
            VisitPrep, session_token, f"/patients/{patient_id}/visit-prep"
        )

    async def get_memory(self, session_token: str | None, patient_id: str) -> list[MemoryEntry]:
        response = await self._change(
            "GET", f"/patients/{patient_id}/memory", session_token, (200,)
        )
        try:
            return [MemoryEntry.model_validate(entry) for entry in response.json()]
        except (ValueError, TypeError) as error:
            raise BackendUnavailable("unreadable reports") from error

    async def preview_memory(
        self, session_token: str | None, patient_id: str, entry: dict[str, Any]
    ) -> EntryPreview:
        response = await self._change(
            "POST",
            f"/patients/{patient_id}/memory/preview",
            session_token,
            (200,),
            json=entry,
            timeout=ASK_TIMEOUT_SECONDS,
        )
        return self._parse(EntryPreview, response)

    async def save_memory(
        self, session_token: str | None, patient_id: str, section: str, entry: dict[str, Any]
    ) -> MemoryEntry:
        if section not in ("symptoms", "doses", "questions"):
            raise ValueError("Unknown report category")
        response = await self._change(
            "POST", f"/patients/{patient_id}/{section}", session_token, (201,), json=entry
        )
        return self._parse(MemoryEntry, response)

    async def delete_memory(
        self, session_token: str | None, patient_id: str, entry_id: str | None = None
    ) -> None:
        path = f"/patients/{patient_id}/memory" + (f"/{entry_id}" if entry_id else "")
        await self._change("DELETE", path, session_token, (204,), params={"confirm": "true"})
