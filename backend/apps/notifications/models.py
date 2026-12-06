"""Notification channels and the delivery outbox."""

from django.db import models
from django.db.models import Q
from django.utils import timezone


class Channel(models.Model):
    class Type(models.TextChoices):
        EMAIL = "email", "email"
        WEBHOOK = "webhook", "webhook"

    name = models.CharField(max_length=128)
    type = models.CharField(max_length=16, choices=Type.choices)
    target = models.CharField(max_length=2000)
    secret = models.CharField(max_length=128, blank=True, default="")
    enabled = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "notifications_channel"
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class ChannelProbe(models.Model):
    channel = models.ForeignKey(Channel, on_delete=models.CASCADE, related_name="probe_links")
    probe = models.ForeignKey(
        "probes.Probe", on_delete=models.CASCADE, related_name="notification_links"
    )
    on_open = models.BooleanField(default=True)
    on_close = models.BooleanField(default=True)
    on_flapping = models.BooleanField(default=False)

    class Meta:
        db_table = "notifications_channel_probe"
        constraints = [
            models.UniqueConstraint(fields=["channel", "probe"], name="channel_probe_unique")
        ]

    def __str__(self) -> str:
        return f"{self.channel_id}->{self.probe_id}"


class Outbox(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "pending"
        SENDING = "sending", "sending"
        SENT = "sent", "sent"
        FAILED = "failed", "failed"
        DEAD = "dead", "dead"

    channel = models.ForeignKey(
        Channel,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="outbox",
    )
    recipient = models.EmailField(blank=True, default="")
    event_type = models.CharField(max_length=64)
    dedupe_key = models.CharField(max_length=160)
    payload = models.JSONField(default=dict)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING)
    attempts = models.PositiveIntegerField(default=0)
    next_attempt_at = models.DateTimeField(default=timezone.now)
    last_error = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "notifications_outbox"
        ordering = ["next_attempt_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["channel", "event_type", "dedupe_key"],
                condition=Q(channel__isnull=False),
                name="outbox_channel_dedupe",
            ),
            models.UniqueConstraint(
                fields=["recipient", "event_type", "dedupe_key"],
                condition=~Q(recipient=""),
                name="outbox_recipient_dedupe",
            ),
        ]
        indexes = [models.Index(fields=["status", "next_attempt_at"], name="outbox_due")]

    def __str__(self) -> str:
        return f"{self.event_type} ({self.status})"


class SMTPConfig(models.Model):
    """Singleton SMTP delivery configuration managed from the admin UI."""

    class Security(models.TextChoices):
        STARTTLS = "starttls", "STARTTLS"
        SSL = "ssl", "SSL/TLS"
        NONE = "none", "None"

    enabled = models.BooleanField(default=False)
    host = models.CharField(max_length=255, blank=True, default="")
    port = models.PositiveIntegerField(default=587)
    username = models.CharField(max_length=255, blank=True, default="")
    password_ciphertext = models.TextField(blank=True, default="")
    security = models.CharField(max_length=16, choices=Security.choices, default=Security.STARTTLS)
    from_email = models.CharField(max_length=255, blank=True, default="")
    timeout = models.PositiveIntegerField(default=10)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "notifications_smtp_config"

    def __str__(self) -> str:
        return f"SMTP ({self.host or 'disabled'})"

    @classmethod
    def load(cls) -> "SMTPConfig":
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj
