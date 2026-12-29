"""Delivery of password-reset and activation messages (Phase 236).

Peak had no email channel before this phase. This module is the one place a message leaves Peak:
a small interface (``deliver(message)``), an SMTP implementation built on the standard library
(no new dependency; works with any SMTP relay or provider), and an unconfigured stand-in that
refuses every send. Tests inject their own recording or failing implementations, so no automated
check ever sends a real message.

A message body carries a one-time link and is therefore a secret: it is never logged, printed,
stored or included in an error. A delivery failure raises ``DeliveryError`` with a short code only.

Configuration (environment only, never printed):

- ``PEAK_SMTP_HOST``, ``PEAK_SMTP_FROM`` — required to enable delivery;
- ``PEAK_SMTP_PORT`` — default 587;
- ``PEAK_SMTP_SECURITY`` — ``starttls`` (default) or ``ssl``. There is no plaintext mode;
- ``PEAK_SMTP_USERNAME`` / ``PEAK_SMTP_PASSWORD`` — optional, used together.
"""

from __future__ import annotations

import os
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Mapping, Optional

SMTP_HOST_ENV = "PEAK_SMTP_HOST"
SMTP_PORT_ENV = "PEAK_SMTP_PORT"
SMTP_FROM_ENV = "PEAK_SMTP_FROM"
SMTP_SECURITY_ENV = "PEAK_SMTP_SECURITY"
SMTP_USERNAME_ENV = "PEAK_SMTP_USERNAME"
SMTP_PASSWORD_ENV = "PEAK_SMTP_PASSWORD"
SMTP_TIMEOUT_SECONDS = 15


class DeliveryError(RuntimeError):
    """A message could not be handed to the delivery channel. ``code`` only; never the message."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class AccountMessage:
    to: str
    subject: str
    body: str

    def __repr__(self) -> str:  # never let a link reach a log through repr()
        return f"AccountMessage(to=<hidden>, subject={self.subject!r}, body=<hidden>)"


class UnconfiguredDelivery:
    """Stands in until SMTP is configured: every send fails as ``not_configured`` (retryable)."""

    configured = False

    def deliver(self, message: AccountMessage) -> None:
        raise DeliveryError("not_configured")


class SmtpDelivery:
    """Send through an SMTP relay, always over TLS with certificate verification."""

    configured = True

    def __init__(self, *, host: str, port: int, sender: str, security: str = "starttls",
                 username: Optional[str] = None, password: Optional[str] = None,
                 timeout: int = SMTP_TIMEOUT_SECONDS):
        if security not in ("starttls", "ssl"):
            raise ValueError(f"{SMTP_SECURITY_ENV} must be starttls or ssl")
        self.host, self.port, self.sender, self.security = host, port, sender, security
        self._username, self._password, self.timeout = username, password, timeout

    def __repr__(self) -> str:
        return f"SmtpDelivery(host={self.host!r}, port={self.port}, security={self.security!r})"

    def deliver(self, message: AccountMessage) -> None:
        email = EmailMessage()
        email["From"] = self.sender
        email["To"] = message.to
        email["Subject"] = message.subject
        email.set_content(message.body)
        context = ssl.create_default_context()
        try:
            if self.security == "ssl":
                client = smtplib.SMTP_SSL(self.host, self.port, timeout=self.timeout,
                                          context=context)
            else:
                client = smtplib.SMTP(self.host, self.port, timeout=self.timeout)
            with client:
                if self.security == "starttls":
                    client.starttls(context=context)
                if self._username:
                    client.login(self._username, self._password or "")
                refused = client.send_message(email)
        except (OSError, smtplib.SMTPException):
            raise DeliveryError("send_failed") from None
        if refused:
            raise DeliveryError("recipient_refused")


def delivery_from_environment(env: Optional[Mapping[str, str]] = None):
    """``SmtpDelivery`` when ``PEAK_SMTP_HOST`` and ``PEAK_SMTP_FROM`` are set, else unconfigured."""
    env = os.environ if env is None else env
    host, sender = env.get(SMTP_HOST_ENV, "").strip(), env.get(SMTP_FROM_ENV, "").strip()
    if not host or not sender:
        return UnconfiguredDelivery()
    return SmtpDelivery(
        host=host, port=int(env.get(SMTP_PORT_ENV, "") or 587), sender=sender,
        security=(env.get(SMTP_SECURITY_ENV, "") or "starttls").strip().lower(),
        username=env.get(SMTP_USERNAME_ENV) or None, password=env.get(SMTP_PASSWORD_ENV) or None,
    )


def reset_message(to: str, name: str, link: str, minutes: int) -> AccountMessage:
    return AccountMessage(
        to=to,
        subject="Reset your Peak password",
        body=(f"Hello {name},\n\n"
              "Someone asked to reset the password for your Peak Consultant Workspace account.\n"
              f"To choose a new password, open this link within {minutes} minutes:\n\n{link}\n\n"
              "The link works once. If you did not ask for this, ignore this message: your "
              "current password keeps working.\n\nPeak Inventory Solutions\n"),
    )


def activation_message(to: str, name: str, link: str, hours: int) -> AccountMessage:
    return AccountMessage(
        to=to,
        subject="Activate your Peak account",
        body=(f"Hello {name},\n\n"
              "A Peak Admin created a Peak Consultant Workspace account for you.\n"
              f"To set your password and activate it, open this link within {hours} hours:\n\n"
              f"{link}\n\nThe link works once.\n\nPeak Inventory Solutions\n"),
    )
