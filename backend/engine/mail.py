"""Unified outbound email delivery using DB-configured SMTP or Django settings."""

import re

from django.conf import settings
from django.core.mail import get_connection, send_mail

from apps.notifications.models import SMTPConfig
from apps.probes.crypto import decrypt

_RECIPIENT_SPLIT = re.compile(r"[,;\s]+")


def parse_email_recipients(raw: str) -> list[str]:
    """Split comma/semicolon/whitespace-separated addresses and deduplicate preserving order."""
    seen: set[str] = set()
    recipients: list[str] = []
    for part in _RECIPIENT_SPLIT.split(raw.strip()):
        addr = part.strip()
        if not addr:
            continue
        key = addr.lower()
        if key not in seen:
            seen.add(key)
            recipients.append(addr)
    return recipients


def send_email(
    *,
    subject: str,
    message: str,
    recipients: list[str],
    from_email: str | None = None,
    smtp_config: SMTPConfig | None = None,
) -> None:
    """Send a plain-text email via DB SMTP config when enabled, else Django's email backend."""
    cfg = smtp_config if smtp_config is not None else SMTPConfig.load()
    if cfg.enabled and cfg.host:
        password = decrypt(cfg.password_ciphertext) if cfg.password_ciphertext else None
        connection = get_connection(
            backend="django.core.mail.backends.smtp.EmailBackend",
            host=cfg.host,
            port=cfg.port,
            username=cfg.username or None,
            password=password,
            use_tls=cfg.security == SMTPConfig.Security.STARTTLS,
            use_ssl=cfg.security == SMTPConfig.Security.SSL,
            timeout=cfg.timeout,
        )
        sender = from_email or cfg.from_email or settings.DEFAULT_FROM_EMAIL
        send_mail(
            subject,
            message,
            sender,
            recipients,
            fail_silently=False,
            connection=connection,
        )
        return

    send_mail(
        subject,
        message,
        from_email or settings.DEFAULT_FROM_EMAIL,
        recipients,
        fail_silently=False,
    )
