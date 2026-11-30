"""Sending an email (ADR-0060): by SMTP when it is set up, otherwise into a file.

The file version is for development and for any machine with no mail account, so every alert can be
seen and tested without sending anything. The SMTP password comes from `.env` and is never logged.
"""

import smtplib
from datetime import UTC, datetime
from email.message import EmailMessage
from pathlib import Path
from typing import Protocol

from app.config import Settings

SMTP_TIMEOUT_SECONDS = 10
SSL_PORT = 465


class Mailer(Protocol):
    def send(self, to: str, subject: str, body: str) -> None: ...


class SmtpMailer:
    """Sends through a mail server, such as Gmail's, with a login."""

    def __init__(self, host: str, port: int, user: str, password: str, sender: str) -> None:
        self._host, self._port = host, port
        self._user, self._password, self._sender = user, password, sender

    def send(self, to: str, subject: str, body: str) -> None:
        message = EmailMessage()
        message["From"], message["To"], message["Subject"] = self._sender, to, subject
        message.set_content(body)
        if self._port == SSL_PORT:
            with smtplib.SMTP_SSL(self._host, self._port, timeout=SMTP_TIMEOUT_SECONDS) as server:
                server.login(self._user, self._password)
                server.send_message(message)
            return
        with smtplib.SMTP(self._host, self._port, timeout=SMTP_TIMEOUT_SECONDS) as server:
            server.starttls()
            server.login(self._user, self._password)
            server.send_message(message)


class FileMailer:
    """Writes each message to a text file instead of sending it."""

    def __init__(self, folder: Path) -> None:
        self._folder = folder

    def send(self, to: str, subject: str, body: str) -> None:
        self._folder.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S-%f")
        path = self._folder / f"{stamp}.txt"
        path.write_text(f"To: {to}\nSubject: {subject}\n\n{body}\n", encoding="utf-8")


def get_mailer(settings: Settings) -> Mailer:
    """SMTP when the host, login and sender are all set, otherwise the file version."""
    if settings.smtp_host and settings.smtp_user and settings.smtp_password:
        return SmtpMailer(
            settings.smtp_host,
            settings.smtp_port,
            settings.smtp_user,
            settings.smtp_password,
            settings.alert_from or settings.smtp_user,
        )
    return FileMailer(settings.alerts_outbox_dir)
