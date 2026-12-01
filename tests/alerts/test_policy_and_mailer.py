"""When an alert is warranted, and how it is sent (ADR-0060)."""

import smtplib
from pathlib import Path

import pytest

from app.alerts.mailer import FileMailer, SmtpMailer, get_mailer
from app.alerts.policy import alert_tier
from app.config import Settings
from app.safety.gate import GateResult
from app.safety.rules import Tier


def gate(*, hits=(), runs=(), failures=0, tier=Tier.CARE_TEAM, decided_by="classifier"):
    return GateResult(
        tier=tier,
        decided_by=decided_by,
        rule_hits=list(hits),
        classifier_runs=list(runs),
        classifier_failures=failures,
        fixed_reply=None,
    )


# --- the policy ---


def test_an_emergency_always_alerts():
    assert alert_tier("emergency", 1, None) == 1
    assert alert_tier("emergency", 3, gate(tier=Tier.GENERAL)) == 1  # the model's own 911 reply


def test_a_general_question_never_alerts():
    assert alert_tier("answered", 3, gate(tier=Tier.GENERAL)) is None


def test_a_tier_2_from_the_keyword_rules_alerts():
    assert alert_tier("answered", 2, gate(hits=["swelling"], decided_by="rules")) == 2


def test_a_tier_2_the_classifier_really_gave_alerts():
    runs = [Tier.CARE_TEAM, Tier.CARE_TEAM, Tier.GENERAL]

    assert alert_tier("answered", 2, gate(runs=runs)) == 2


def test_a_tier_2_that_is_only_the_classifier_failing_never_alerts():
    runs = [Tier.CARE_TEAM] * 3  # every run failed, and a failed run counts as Tier 2

    assert alert_tier("fallback", 2, gate(runs=runs, failures=3)) is None
    assert alert_tier("fallback", 2, gate(runs=[], failures=0)) is None


def test_one_real_tier_2_run_among_failures_still_counts():
    runs = [Tier.CARE_TEAM] * 3

    assert alert_tier("answered", 2, gate(runs=runs, failures=2)) == 2


def test_without_a_gate_decision_a_tier_2_does_not_alert():
    assert alert_tier("answered", 2, None) is None


# --- the mailer ---


def test_the_file_mailer_writes_the_message_into_the_folder(tmp_path: Path):
    FileMailer(tmp_path / "outbox").send("aide@example.com", "A subject", "A body")

    (written,) = (tmp_path / "outbox").glob("*.txt")
    assert written.read_text(encoding="utf-8") == (
        "To: aide@example.com\nSubject: A subject\n\nA body\n"
    )


def test_with_no_smtp_settings_the_file_mailer_is_used(tmp_path: Path):
    mailer = get_mailer(Settings(alerts_outbox_dir=tmp_path))

    assert isinstance(mailer, FileMailer)


@pytest.mark.parametrize(
    "partial",
    [
        {"smtp_host": "smtp.example.com"},
        {"smtp_host": "smtp.example.com", "smtp_user": "me@example.com"},
        {"smtp_user": "me@example.com", "smtp_password": "secret"},
    ],
)
def test_a_half_set_up_account_does_not_try_to_send(tmp_path: Path, partial):
    assert isinstance(get_mailer(Settings(alerts_outbox_dir=tmp_path, **partial)), FileMailer)


def test_a_complete_account_uses_smtp_and_the_sender_defaults_to_the_login():
    settings = Settings(
        smtp_host="smtp.example.com", smtp_port=587, smtp_user="me@example.com", smtp_password="pw"
    )

    mailer = get_mailer(settings)

    assert isinstance(mailer, SmtpMailer)
    assert mailer._sender == "me@example.com"


class FakeServer:
    """Stands in for a mail server and records what the mailer did."""

    log: list[tuple]

    def __init__(self, host, port, timeout=None):
        self.log.append(("connect", host, port, timeout))

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def starttls(self):
        self.log.append(("starttls",))

    def login(self, user, password):
        self.log.append(("login", user, password))

    def send_message(self, message):
        self.log.append(("send", message["From"], message["To"], message["Subject"]))


@pytest.fixture
def server_log(monkeypatch: pytest.MonkeyPatch) -> list[tuple]:
    log: list[tuple] = []
    FakeServer.log = log
    monkeypatch.setattr(smtplib, "SMTP_SSL", FakeServer)
    monkeypatch.setattr(smtplib, "SMTP", FakeServer)
    return log


def test_port_465_connects_with_ssl_logs_in_and_sends(server_log):
    mailer = SmtpMailer("smtp.gmail.com", 465, "bot@gmail.com", "app-password", "bot@gmail.com")

    mailer.send("aide@example.com", "Subject", "Body")

    assert server_log == [
        ("connect", "smtp.gmail.com", 465, 10),
        ("login", "bot@gmail.com", "app-password"),
        ("send", "bot@gmail.com", "aide@example.com", "Subject"),
    ]


def test_another_port_starts_encryption_before_logging_in(server_log):
    SmtpMailer("smtp.example.com", 587, "u", "p", "u@example.com").send("a@example.com", "S", "B")

    assert [step[0] for step in server_log] == ["connect", "starttls", "login", "send"]
