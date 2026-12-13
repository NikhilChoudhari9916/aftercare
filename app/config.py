import os
from functools import lru_cache
from pathlib import Path
from typing import Literal, Self
from urllib.parse import urlsplit

from dotenv import load_dotenv
from pydantic import BaseModel, ConfigDict, Field, model_validator

PROJECT_ROOT = Path(__file__).resolve().parent.parent
LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
RED_FLAGS_FILE = PROJECT_ROOT / "data" / "red_flags.yaml"
PROMPTS_DIR = PROJECT_ROOT / "prompts"

# What the model service charges, in US dollars per million tokens: (input, output). From
# https://platform.claude.com/docs/en/about-claude/pricing, checked 2026-11-30. The token counts
# are the record; a dollar figure is only an estimate from this table (ADR-0055). Prompt caching
# is not used, so its prices are left out. Haiku 5.5 costs more for a prompt over 100,000 tokens.
MODEL_PRICES: dict[str, tuple[float, float]] = {
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-opus-5-5": (4.0, 20.0),
}
LONG_PROMPT_PRICES: dict[str, tuple[float, float]] = {"claude-haiku-5-5": (0.50, 2.50)}
LONG_PROMPT_TOKENS = 100_000


class Settings(BaseModel):
    """All configuration lives here. Each field reads the env variable named like it, uppercased."""

    model_config = ConfigDict(frozen=True)

    app_env: Literal["development", "test", "production"] = "development"
    database_url: str = "sqlite:///aftercare.db"
    storage_dir: Path = Path("storage")

    backend_url: str = "http://localhost:8000"
    ui_url: str = "http://localhost:8080"

    google_client_id: str = ""
    google_client_secret: str = ""
    login_state_secret: str = ""

    session_idle_hours: int = 12
    invite_days: int = 7  # how long an aide invitation can be accepted (ADR-0032)
    max_aides_per_patient: int = 5  # people with access plus invitations still open
    # Against invite flooding (ADR-0060). Revoked and expired invitations are not "open", but all
    # of them count toward the 24-hour limit, so cancelling and re-inviting cannot get around it.
    max_open_invites_per_patient: int = 10
    max_invites_per_day: int = 20
    # Emergency alerts to an aide (ADR-0060). With no SMTP settings, alerts go to files.
    smtp_host: str = ""
    smtp_port: int = 465
    smtp_user: str = ""
    smtp_password: str = ""
    alert_from: str = ""
    alerts_outbox_dir: Path = Path("outbox")
    alert_cooldown_minutes: int = 30  # at most one alert to an aide in this time
    alert_test_cooldown_minutes: int = 5  # and one test message in this time
    session_max_days: int = 7
    # Retention (ADR-0031 rule 4, ADR-0062). At least 1 so a typo cannot delete everyone at once.
    patient_retention_days: int = Field(default=30, ge=1)  # days kept after the discharge date
    invite_retention_days: int = Field(default=30, ge=1)  # days a finished invite is kept
    cleanup_interval_hours: float = Field(default=0, ge=0)  # 0 = the app does not run it itself
    # Request traces (ADR-0064): no patient text; rows with no patient are kept this many days.
    tracing_enabled: bool = True
    trace_retention_days: int = Field(default=30, ge=1)
    # Questions answered at once; more get a care-team-led "busy" reply (ADR-0064).
    max_concurrent_questions: int = Field(default=8, ge=1)

    model_main: str = "claude-sonnet-5-5"
    model_fast: str = "claude-haiku-5-5"
    model_strong: str = "claude-opus-5-5"

    max_pdf_mb: int = 10
    max_pdf_pages: int = 30

    anthropic_api_key: str = ""
    llm_timeout_seconds: float = 60.0
    job_workers: int = 2
    # Uploads allowed to wait behind the workers. A full line gets a polite "try again soon".
    job_queue_limit: int = 20
    max_extraction_attempts: int = 2
    # prompts/answer_agent_system_prompt_{version}.txt. v13 is v11 plus a drug label's general
    # use, in plain words, for a question read as "what is it for" (ADR-0070).
    answer_prompt_version: str = "v13"
    max_tool_calls: int = 6
    agent_timeout_seconds: float = 30.0
    # Every model call in one question must end by then: the safety check's 10 seconds plus
    # the agent's 30. A call that would run past it is cut short, and no new one starts.
    question_deadline_seconds: float = 40.0
    # prompts/router_system_prompt_{version}.txt. v4 is v2's SUMMARY and SCHEDULE routes plus
    # the reading of what a message asks (ADR-0070); v3 (one medication agent) is kept.
    router_prompt_version: str = "v4"
    # The summary and schedule agents (ADR-0063), on by default since ADR-0074 (user-directed
    # 2026-12-12): the specialist agents and the orchestrator are what the project is.
    specialist_agents: bool = True
    summary_prompt_version: str = "v2"  # prompts/summary_agent_system_prompt_{version}.txt
    # prompts/schedule_agent_system_prompt_{version}.txt; v2 may answer from the patient's own
    # schedule, cited as [S1] (ADR-0076).
    schedule_prompt_version: str = "v3"  # v3: no uncited heading line; a day's list may be longer
    # A day's medicines, one line per time of day (live check, 2026-12-12: about 45 words).
    schedule_answer_words: int = 90
    # The orchestrator (ADR-0065), on by default since ADR-0074: a planner splits a question into
    # 1-3 parts, each answered by the code paths or a specialist, then code merges them. It needs
    # SPECIALIST_AGENTS too.
    orchestrator: bool = True
    # prompts/planner_system_prompt_{version}.txt; v2 adds the same reading to each part.
    planner_prompt_version: str = "v2"
    planner_max_tokens: int = 600
    max_plan_parts: int = 3
    # prompts/extraction_system_prompt_{version}.txt. v2 adds PAUSED and NOT_STATED (ADR-0049),
    # v3 adds allergies, pending results and alerts (ADR-0050). v3 became the default after three
    # real-model runs on the four test PDFs (prompts/PROMPT_LOG.md).
    extraction_prompt_version: str = "v3"
    answer_max_tokens: int = 3000  # room for the model's thinking as well as the answer
    router_max_tokens: int = 400
    # What Ask shows: the model's own answer once the checks pass, with the original wording
    # beneath it (ADR-0059), or only original excerpts (ADR-0046). Env: ANSWER_RELEASE.
    answer_release: Literal["model", "excerpts"] = "model"
    reminder_time_prompt_version: str = "v1"  # prompts/reminder_time_system_prompt_{v}.txt
    reminder_time_max_tokens: int = 60
    reminder_time_max_chars: int = 200
    memory_preview_seconds: int = Field(default=600, ge=30, le=3600)
    memory_max_entries: int = Field(default=300, ge=1, le=3000)
    max_question_chars: int = 500
    session_memory_turns: int = 10  # CLAUDE.md section 9: the last 10 turns
    classifier_runs: int = 3  # ADR-0005: run the safety classifier 3 times, take the most severe
    classifier_timeout_seconds: float = 10.0

    # Public drug-name and drug-label services. Only medicine names are ever sent to them.
    rxnav_base_url: str = "https://rxnav.nlm.nih.gov/REST"
    openfda_base_url: str = "https://api.fda.gov"
    # Let Ask look a confirmed medicine up on the FDA drug label when the papers do not say what
    # it is for (ADR-0048). Only the medicine's name leaves this machine. Off in tests.
    fda_label_lookup: bool = True
    # "What is each of my medicines for?" (ADR-0069): the papers' own reason when they give one,
    # else the drug label's purpose in plain words, written by the fast model and checked by code
    # against the label's exact words; a sentence that fails shows the label's own words instead.
    # Needs FDA_LABEL_LOOKUP. Off, the question keeps the medicine-list path (ADR-0061).
    label_purposes: bool = True
    label_explainer_prompt_version: str = "v1"  # prompts/label_purpose_explainer_system_prompt_
    label_explainer_max_tokens: int = 1200
    # One label lookup per medicine runs outside the agent's tool limit, so the step stops
    # starting new lookups after this long; the rest are sent to the pharmacist.
    label_lookup_seconds: float = 20.0
    # The diet agent (ADR-0073, on since the owner's decision of 2026-12-12): a specialist agent
    # under the orchestrator for "what should I eat?". It reads the papers, a sourced guidance
    # list with this patient's cautions, and drug-label warnings, and writes the answer; code
    # checks it. On, the router and planner prompts below replace the default ones (they add the
    # DIET route). A clinician has not yet reviewed data/diet_guidance.yaml.
    diet_agent: bool = True
    # prompts/diet_agent_system_prompt_{version}.txt; v3 reads the condition the papers name and
    # official diet advice for it (owner's request, 2026-12-12).
    diet_agent_prompt_version: str = "v3"
    diet_router_prompt_version: str = (
        "v7"  # v6 plus food-with-medicine on MEDICINE, "these" unclear
    )
    diet_planner_prompt_version: str = "v5"  # v4 plus the same two rules as router v7
    # A list of foods, one cited line each; a live check gave about 140 words (2026-12-12).
    diet_answer_words: int = 180
    external_timeout_seconds: float = 5.0
    # One drug-label lookup may try several names and fields; all of it stops by then.
    external_total_seconds: float = 10.0
    external_cache_days: int = 7  # CLAUDE.md section 15: refresh weekly
    label_section_chars: int = 1500  # keeps a tool result short enough to read and cite

    # Embedding search (ADR-0028). The model runs on this machine, so no patient text leaves it.
    embeddings_enabled: bool = True  # falls back to keywords on its own if the model is missing
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_min_similarity: float = 0.3  # below this a passage is not a meaningful match
    # Load the model when the backend starts and index a patient's papers when they confirm, so a
    # question never waits for either. Off only in tests, which must not load the real model.
    embeddings_warm_up: bool = True

    # Answer limits checked after every answer (CLAUDE.md section 6). The prompt asks for under
    # 40 words at about a 6th-grade level; the limits leave room for how rough `textstat` is on
    # very short text (the prompt's own example answer scores 7.8).
    max_answer_words: int = 45
    # A question about several or all medicines gets one short sentence for each (ADR-0070).
    words_per_listed_medicine: int = 16
    # The paper-support check's reply limit: at least this, or this much per claim (ADR-0070).
    support_check_max_tokens: int = 1000
    support_check_tokens_per_claim: int = 450
    max_reading_grade: float = 9.0

    log_patient_text: bool = False
    dev_login: bool = False

    @model_validator(mode="after")
    def _check_dev_login_is_local(self) -> Self:
        """The test login may only exist on a developer's own machine (ADR-0037)."""
        if self.dev_login:
            if self.app_env == "production":
                raise ValueError("DEV_LOGIN must be off when APP_ENV=production")
            if urlsplit(self.backend_url).hostname not in LOCAL_HOSTS:
                raise ValueError("DEV_LOGIN is only allowed when BACKEND_URL is a local address")
        return self

    @model_validator(mode="after")
    def _check_production_safety(self) -> Self:
        if self.app_env == "production":
            if self.log_patient_text:
                raise ValueError("LOG_PATIENT_TEXT must be off when APP_ENV=production")
            missing = [
                name.upper()
                for name in (
                    "google_client_id",
                    "google_client_secret",
                    "login_state_secret",
                    "anthropic_api_key",
                )
                if not getattr(self, name)
            ]
            if missing:
                raise ValueError(f"Missing required settings in production: {', '.join(missing)}")
        return self

    @property
    def cookies_secure(self) -> bool:
        """Secure cookies everywhere except plain-http local development (ADR-0033)."""
        return self.app_env == "production" or self.backend_url.startswith("https://")

    @classmethod
    def from_env(cls) -> Self:
        values = {
            name: os.environ[name.upper()]
            for name in cls.model_fields
            if name.upper() in os.environ
        }
        return cls(**values)


@lru_cache
def get_settings() -> Settings:
    # Tests must never pick up a developer's real keys from .env (they would call the real API).
    if os.environ.get("APP_ENV") != "test":
        load_dotenv(PROJECT_ROOT / ".env")
    return Settings.from_env()
