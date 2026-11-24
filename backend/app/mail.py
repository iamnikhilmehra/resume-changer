import logging
import smtplib
from email.message import EmailMessage
from typing import Protocol

from app.config import Settings

log = logging.getLogger(__name__)


class Mailer(Protocol):
    def send(self, to: str, subject: str, text: str) -> None: ...


class LogMailer:
    """Development only: prints the mail, including its link, instead of sending it."""

    def send(self, to: str, subject: str, text: str) -> None:
        log.info("Mail to %s: %s\n%s", to, subject, text)


class SmtpMailer:
    def __init__(self, settings: Settings):
        self._settings = settings

    def send(self, to: str, subject: str, text: str) -> None:
        s = self._settings
        message = EmailMessage()
        message["From"], message["To"], message["Subject"] = s.mail_from, to, subject
        message.set_content(text)
        try:
            with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=20) as server:
                server.starttls()
                if s.smtp_user:
                    server.login(s.smtp_user, s.smtp_password.get_secret_value())
                server.send_message(message)
        except (OSError, smtplib.SMTPException):
            # The person can ask for the mail again; never put the address or link in the log.
            log.exception("Could not send mail: %s", subject)


def build_mailer(settings: Settings) -> Mailer:
    return SmtpMailer(settings) if settings.mail_mode == "smtp" else LogMailer()
