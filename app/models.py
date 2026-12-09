from datetime import UTC, date, datetime
from enum import StrEnum
from uuid import uuid4

from sqlalchemy import UniqueConstraint
from sqlmodel import Field, SQLModel


def new_id() -> str:
    return str(uuid4())


def utc_now() -> datetime:
    return datetime.now(UTC)


class Role(StrEnum):
    OWNER = "OWNER"
    AIDE = "AIDE"


class AccessStatus(StrEnum):
    PENDING = "PENDING"
    ACTIVE = "ACTIVE"
    REVOKED = "REVOKED"


class AccessEventKind(StrEnum):
    PATIENT_CREATED = "PATIENT_CREATED"
    DENIED = "DENIED"
    INVITED = "INVITED"
    INVITE_ACCEPTED = "INVITE_ACCEPTED"
    INVITE_REVOKED = "INVITE_REVOKED"
    ACCESS_REVOKED = "ACCESS_REVOKED"
    ALERTS_CHANGED = "ALERTS_CHANGED"


class InviteStatus(StrEnum):
    PENDING = "PENDING"
    ACCEPTED = "ACCEPTED"
    REVOKED = "REVOKED"


class User(SQLModel, table=True):
    id: str = Field(default_factory=new_id, primary_key=True)
    google_sub: str = Field(unique=True, index=True)
    email: str
    display_name: str
    created_at: datetime = Field(default_factory=utc_now)


class Patient(SQLModel, table=True):
    id: str = Field(default_factory=new_id, primary_key=True)
    owner_user_id: str = Field(foreign_key="user.id", index=True)
    discharge_date: date | None = None
    created_at: datetime = Field(default_factory=utc_now)


class PatientAccess(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("patient_id", "user_id"),)

    id: str = Field(default_factory=new_id, primary_key=True)
    patient_id: str = Field(foreign_key="patient.id", index=True)
    user_id: str = Field(foreign_key="user.id", index=True)
    role: Role
    status: AccessStatus = AccessStatus.ACTIVE
    invited_by_user_id: str | None = Field(default=None, foreign_key="user.id")
    created_at: datetime = Field(default_factory=utc_now)
    expires_at: datetime | None = None


class AccessEvent(SQLModel, table=True):
    """Audit trail of access changes. IDs only, never patient text."""

    id: str = Field(default_factory=new_id, primary_key=True)
    kind: AccessEventKind
    # No foreign keys: a denied attempt may name a patient that does not exist.
    patient_id: str | None = None
    user_id: str | None = None
    created_at: datetime = Field(default_factory=utc_now)


class Invite(SQLModel, table=True):
    """An aide invitation by email (ADR-0060). The email is lower-case; no patient text.

    A new table, because `create_all` does not add columns to an existing one. It holds
    a patient_id, so deleting the patient deletes its invites too.
    """

    id: str = Field(default_factory=new_id, primary_key=True)
    patient_id: str = Field(foreign_key="patient.id", index=True)
    email: str = Field(index=True)
    invited_by_user_id: str = Field(foreign_key="user.id")
    status: InviteStatus = InviteStatus.PENDING
    created_at: datetime = Field(default_factory=utc_now)
    expires_at: datetime


class AideAlertSetting(SQLModel, table=True):
    """Which emergency alerts the patient chose to share with one aide (ADR-0060).

    No row means off, which is the default. A row exists only while at least one of the two
    switches is on, and it is deleted when the aide's access is revoked.
    """

    __table_args__ = (UniqueConstraint("patient_id", "user_id"),)

    id: str = Field(default_factory=new_id, primary_key=True)
    patient_id: str = Field(foreign_key="patient.id", index=True)
    user_id: str = Field(foreign_key="user.id", index=True)
    tier1: bool = True  # a possible emergency
    tier2: bool = False  # needs the care team soon: more emails, so off unless chosen
    updated_at: datetime = Field(default_factory=utc_now)


class AlertEvent(SQLModel, table=True):
    """One email to an aide, or one try at it. IDs, tier, time and result: never the question.

    Tier 0 is a test message the patient asked for. The record is also how the cooldown works.
    """

    id: str = Field(default_factory=new_id, primary_key=True)
    patient_id: str = Field(index=True)
    aide_user_id: str = Field(index=True)
    tier: int
    sent: bool
    created_at: datetime = Field(default_factory=utc_now, index=True)


class LoginSession(SQLModel, table=True):
    __tablename__ = "session"

    id: str = Field(default_factory=new_id, primary_key=True)
    token_hash: str = Field(unique=True, index=True)
    user_id: str = Field(foreign_key="user.id", index=True)
    created_at: datetime = Field(default_factory=utc_now)
    last_seen_at: datetime = Field(default_factory=utc_now)
    expires_at: datetime


class JobType(StrEnum):
    EXTRACT = "EXTRACT"


class JobStatus(StrEnum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"


class ProfileStatus(StrEnum):
    DRAFT = "DRAFT"
    CONFIRMED = "CONFIRMED"


class Document(SQLModel, table=True):
    """An uploaded PDF. The file lives in storage; only IDs and counts are kept here."""

    id: str = Field(default_factory=new_id, primary_key=True)
    patient_id: str = Field(foreign_key="patient.id", index=True)
    uploaded_at: datetime = Field(default_factory=utc_now)
    page_count: int


class DocumentPage(SQLModel, table=True):
    id: str = Field(default_factory=new_id, primary_key=True)
    document_id: str = Field(foreign_key="document.id", index=True)
    patient_id: str = Field(index=True)
    number: int
    text: str


class Job(SQLModel, table=True):
    """Slow work that runs in the background (ADR-0034). Never holds patient text."""

    id: str = Field(default_factory=new_id, primary_key=True)
    patient_id: str = Field(foreign_key="patient.id", index=True)
    document_id: str | None = Field(default=None, foreign_key="document.id")
    type: JobType
    status: JobStatus = JobStatus.QUEUED
    step: str | None = None
    error_code: str | None = None
    created_at: datetime = Field(default_factory=utc_now)
    started_at: datetime | None = None
    finished_at: datetime | None = None


class ProfileVersion(SQLModel, table=True):
    """One extraction of one document. DRAFT until the patient has decided on every item."""

    id: str = Field(default_factory=new_id, primary_key=True)
    patient_id: str = Field(foreign_key="patient.id", index=True)
    document_id: str = Field(foreign_key="document.id")
    version: int
    status: ProfileStatus = ProfileStatus.DRAFT
    discharge_date: str | None = None
    injection_flags: str = "[]"  # JSON: page, kind, short excerpt
    created_at: datetime = Field(default_factory=utc_now)
    confirmed_at: datetime | None = None


class VisitStatus(StrEnum):
    BOOKED = "BOOKED"
    NOT_BOOKED = "NOT_BOOKED"


class MedicinePlan(SQLModel, table=True):
    """The patient's own reminder times for one confirmed medicine (ADR-0042).

    Their choice, not the papers: the papers' words stay in ProfileItem, untouched.
    """

    id: str = Field(default_factory=new_id, primary_key=True)
    patient_id: str = Field(foreign_key="patient.id", index=True)
    profile_item_id: str = Field(foreign_key="profileitem.id", unique=True, index=True)
    times: str  # JSON list of "HH:MM", sorted; may be empty ("no reminders")
    updated_at: datetime = Field(default_factory=utc_now)


class VisitPlan(SQLModel, table=True):
    """The patient's plan for one confirmed visit: booked, or not booked yet (ADR-0042)."""

    id: str = Field(default_factory=new_id, primary_key=True)
    patient_id: str = Field(foreign_key="patient.id", index=True)
    profile_item_id: str = Field(foreign_key="profileitem.id", unique=True, index=True)
    status: VisitStatus
    planned_date: date | None = None
    planned_time: str | None = None  # "HH:MM"
    call_on: date | None = None  # when to be reminded to call and book
    updated_at: datetime = Field(default_factory=utc_now)


class ProfileItem(SQLModel, table=True):
    """One extracted fact. `data` is the JSON of the typed item (see app/extraction/schema.py)."""

    id: str = Field(default_factory=new_id, primary_key=True)
    profile_version_id: str = Field(foreign_key="profileversion.id", index=True)
    patient_id: str = Field(index=True)
    section: str
    position: int
    data: str
    quote_status: str  # "verified" or "not_found"
    confirmed: bool = False


class PossibleMissedLine(SQLModel, table=True):
    """A line of the papers that mentions a dose but is not in the extracted list (ADR-0051).

    Contains patient text, like ProfileItem. Never log it. It is a warning only: the patient is
    asked to look at it before confirming, and it stays on the Summary afterwards.
    """

    id: str = Field(default_factory=new_id, primary_key=True)
    patient_id: str = Field(index=True)
    profile_version_id: str = Field(foreign_key="profileversion.id", index=True)
    page: int
    excerpt: str
    acknowledged: bool = False


class ProfileChange(SQLModel, table=True):
    """Confirmation edits, kept separately from immutable original DocumentPage text.

    Contains patient data, like ProfileItem. Never log it. item_id is intentionally not a
    foreign key: a removal must retain its history after the profile item is deleted.
    """

    id: str = Field(default_factory=new_id, primary_key=True)
    patient_id: str = Field(index=True)
    profile_version_id: str = Field(foreign_key="profileversion.id", index=True)
    item_id: str
    section: str
    before_data: str
    after_data: str | None = None
    created_at: datetime = Field(default_factory=utc_now)


class RetrievalState(SQLModel, table=True):
    """Approval and completion of one confirmed profile's search index. No patient text."""

    profile_version_id: str = Field(foreign_key="profileversion.id", primary_key=True)
    patient_id: str = Field(index=True)
    include_document_text: bool = False
    ready: bool = False


class ChunkSource(StrEnum):
    DOCUMENT = "DOCUMENT"  # the patient's own papers; cited as [D#]
    LABEL = "LABEL"  # an FDA label section; cited as [L#] (later)
    TERM = "TERM"  # a MedlinePlus definition; cited as [T#] (later)


class Chunk(SQLModel, table=True):
    """A piece of the patient's confirmed papers that search can return (CLAUDE.md section 15).

    Rebuilt from scratch each time the patient confirms, so it never holds anything they removed.
    Holds patient text: it is deleted with the patient and never logged (ADR-0031).
    """

    id: str = Field(default_factory=new_id, primary_key=True)
    patient_id: str = Field(index=True)
    profile_version_id: str = Field(foreign_key="profileversion.id", index=True)
    source: ChunkSource
    ref: str  # what an answer cites, such as "D3"
    position: int  # 1, 2, 3... in the order the chunks were made; the number inside `ref`
    page: int
    section: str
    text: str


class LLMUsage(SQLModel, table=True):
    """One row per model call that got an answer: counts, model, purpose and time. No text.

    ADR-0055. A new table, because `create_all` does not add columns to an existing one. The
    cost is an estimate in millionths of a dollar from `MODEL_PRICES`; None for a model with no
    listed price. The row is tied to a patient, so deleting the patient deletes it too.
    """

    id: str = Field(default_factory=new_id, primary_key=True)
    patient_id: str = Field(index=True)
    user_id: str | None = Field(default=None, index=True)
    created_at: datetime = Field(default_factory=utc_now, index=True)
    purpose: str  # upload_extract, safety_classifier, router, agent, support_check or other
    model: str
    input_tokens: int
    output_tokens: int
    cost_micro_usd: int | None = None
    duration_ms: int = 0


class MemoryConfirmation(SQLModel, table=True):
    """A used preview ID until it expires. No report text; prevents replay after forget/edit."""

    id: str = Field(primary_key=True)
    patient_id: str = Field(foreign_key="patient.id", index=True)
    expires_at: int


class PatientMemoryEntry(SQLModel, table=True):
    """A confirmed patient report, separate from paperwork and the question/search pipeline.

    Contains patient text: never put it in console/audit logs. The document version scopes the
    discharge episode. A correction replaces a report only after a new safety preview.
    """

    id: str = Field(default_factory=new_id, primary_key=True)
    patient_id: str = Field(foreign_key="patient.id", index=True)
    user_id: str = Field(foreign_key="user.id")
    profile_version_id: str = Field(foreign_key="profileversion.id", index=True)
    kind: str
    occurred_at: datetime
    text: str = ""
    medicine_item_id: str | None = None
    medicine_name: str | None = None
    dose_status: str | None = None
    safety_tier: int
    confirmation_id: str = Field(unique=True)
    confirmed_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class QALog(SQLModel, table=True):
    """One row per question: IDs, names, counts and timings. Never the question or the answer.

    CLAUDE.md section 9 and ADR-0031: a log row must hold no patient text, so a debugging session
    sees what happened (which tier, which tools, which checks failed) without health data.
    """

    id: str = Field(default_factory=new_id, primary_key=True)
    patient_id: str = Field(index=True)
    user_id: str = Field(index=True)
    created_at: datetime = Field(default_factory=utc_now)
    tier: int  # 1, 2 or 3, from the safety gate
    decided_by: str  # rules, classifier or nothing_to_check
    task: str  # MEDICINE, SCHEDULE, SUMMARY, OUT_OF_SCOPE, or NONE when the gate stopped it
    outcome: str  # emergency, answered, redirect, out_of_scope or fallback
    cited_ids: str = "[]"  # JSON list such as ["D1", "L1"]
    tool_names: str = "[]"  # JSON list of tool names, in the order they were called
    tool_calls: int = 0
    validator_checks: str = "[]"  # JSON list of the check names that failed, over all tries
    attempts: int = 0  # how many answers were checked (1 or 2)
    retrieval_mode: str = ""  # keyword or hybrid
    gate_ms: int = 0
    total_ms: int = 0


class RequestTrace(SQLModel, table=True):
    """One row per traced backend request (ADR-0064). Never patient text.

    Every field is an ID, a fixed name, a number, a time or a category, so the metrics and the
    reliability report can be built without health data. Deleted with the patient (ADR-0062);
    a row with no patient is deleted after `trace_retention_days`.
    """

    id: str = Field(primary_key=True)  # the request ID, also sent back as X-Request-ID
    created_at: datetime = Field(default_factory=utc_now, index=True)
    workflow: str  # ask, upload, profile, summary, schedule, plan, calendar, ... or other
    route: str  # the route template, such as /patients/{patient_id}/ask, never the filled-in path
    method: str
    patient_id: str | None = Field(default=None, index=True)
    user_id: str | None = Field(default=None, index=True)
    http_status: int | None = None
    outcome: str | None = None  # for Ask, QALog's outcome; otherwise ok or error
    error_category: str | None = None  # one of app.tracing.ErrorCategory
    total_ms: int | None = None


class TraceStep(SQLModel, table=True):
    """One step inside a traced request: a graph node, a tool or model call, a page (ADR-0064)."""

    id: str = Field(default_factory=new_id, primary_key=True)
    request_id: str = Field(index=True)
    patient_id: str | None = Field(default=None, index=True)  # copied, so deletion is direct
    created_at: datetime = Field(default_factory=utc_now)
    seq: int  # 1, 2, 3 ... in the order the steps started
    step: str  # a fixed name: a node, tool:<name>, model:<purpose>, job:<node> or a workflow
    status: str  # one of app.tracing.StepStatus
    error_category: str | None = None
    attempt: int = 1
    ms: int
    input_tokens: int | None = None  # model: steps only
    output_tokens: int | None = None
