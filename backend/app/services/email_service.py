"""Outgoing email over SMTP.

Sent from FastAPI background tasks, not Celery: the worker runs one job at a
time on Windows, so an email could wait hours behind a migration.
"""

from __future__ import annotations

import logging
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import localtime, make_msgid, parseaddr
from functools import lru_cache
from html import escape

from app.config import settings

logger = logging.getLogger(__name__)

SMTP_TIMEOUT_SECONDS = 15


def send_reset_link(to: str, link: str) -> None:
    _send(
        to,
        f"Reset your {settings.app_name} password",
        f"Someone asked to reset the {settings.app_name} password for {to}.\n\n"
        f"If it was you, open this link to continue:\n\n{link}\n\n"
        f"It works once and expires in {settings.password_reset_expire_minutes} minutes.\n\n"
        "If it wasn't you, ignore this email. Your password has not changed.",
        link=link,
    )


def send_password_changed(to: str) -> None:
    _send(
        to,
        f"Your {settings.app_name} password was changed",
        f"The {settings.app_name} password for {to} was just changed, and every other "
        "session was signed out.\n\n"
        "If it wasn't you, contact your administrator straight away.",
    )


def send_test(to: str) -> None:
    """Send a test message, raising if the mail server refuses it."""
    subject = f"{settings.app_name} test email"
    _deliver(_message(to, subject, f"Email from {settings.app_name} is working."))


def _send(to: str, subject: str, body: str, *, link: str | None = None) -> None:
    """Send one message. Failures are logged: the request has already been answered."""
    if not settings.email_configured:
        return
    try:
        _deliver(_message(to, subject, body, link))
    except OSError as exc:  # includes every smtplib error
        logger.error("Could not send %r to %s: %s", subject, to, exc)


def _message(to: str, subject: str, body: str, link: str | None = None) -> EmailMessage:
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = settings.mail_from
    message["To"] = to
    message["Date"] = localtime()
    message["Message-ID"] = make_msgid(domain=parseaddr(settings.mail_from)[1].rpartition("@")[2])
    message["Auto-Submitted"] = "auto-generated"
    message.set_content(body)
    if link:
        html = escape(body).replace(
            escape(link), f'<a href="{escape(link)}">Choose a new password</a>'
        )
        message.add_alternative(html.replace("\n", "<br>\n"), subtype="html")
    return message


def _deliver(message: EmailMessage) -> None:
    with _connect() as client:
        if settings.smtp_username:
            client.login(settings.smtp_username, settings.smtp_password)
        client.send_message(message)


@lru_cache
def _tls_context() -> ssl.SSLContext:
    """Built once: loading the CA store takes long enough to slow the next
    request, which would hint that the last one sent an email."""
    return ssl.create_default_context()


def _connect() -> smtplib.SMTP:
    address = (settings.smtp_host, settings.smtp_port)
    if settings.smtp_security == "tls":
        return smtplib.SMTP_SSL(*address, timeout=SMTP_TIMEOUT_SECONDS, context=_tls_context())
    client = smtplib.SMTP(*address, timeout=SMTP_TIMEOUT_SECONDS)
    if settings.smtp_security == "starttls":
        try:
            client.starttls(context=_tls_context())  # fails if the server offers no TLS
        except OSError:
            client.close()
            raise
    return client
