"""Enqueue probe events and dispatch the notification outbox."""

import hashlib
import hmac
import json
import logging
import time
from datetime import timedelta

import httpx
from django.db.models import F
from django.utils import timezone

from apps.notifications.models import ChannelProbe, Outbox
from engine.mail import parse_email_recipients, send_email

logger = logging.getLogger(__name__)

BACKOFF = [
    timedelta(minutes=1),
    timedelta(minutes=5),
    timedelta(minutes=15),
    timedelta(hours=1),
    timedelta(hours=4),
]
MAX_ATTEMPTS = len(BACKOFF) + 1

_EVENT_FLAGS = {
    "episode.opened": "on_open",
    "episode.closed": "on_close",
    "episode.flapping": "on_flapping",
}


def enqueue_episode_event(
    *,
    probe_id: int,
    probe_name: str,
    event_type: str,
    episode_id: int,
    occurred_at,
    cause_error_class: str,
    flapping: bool = False,
) -> int:
    flag = _EVENT_FLAGS.get(event_type)
    if flag is None:
        return 0
    payload = {
        "event": event_type,
        "occurred_at": occurred_at.isoformat(),
        "probe": {"id": probe_id, "name": probe_name},
        "episode": {
            "id": episode_id,
            "started_at": occurred_at.isoformat(),
            "cause_error_class": cause_error_class,
            "flapping": flapping,
        },
    }
    dedupe_key = f"{episode_id}:{occurred_at.isoformat()}"
    created = 0
    links = ChannelProbe.objects.filter(probe_id=probe_id, channel__enabled=True).select_related(
        "channel"
    )
    for link in links:
        if not getattr(link, flag):
            continue
        _, was_created = Outbox.objects.get_or_create(
            channel=link.channel,
            event_type=event_type,
            dedupe_key=dedupe_key,
            defaults={"payload": payload, "next_attempt_at": timezone.now()},
        )
        created += int(was_created)
    return created


def enqueue_recipient_email(
    *, recipient: str, event_type: str, dedupe_key: str, payload: dict
) -> bool:
    _, created = Outbox.objects.get_or_create(
        recipient=recipient,
        event_type=event_type,
        dedupe_key=dedupe_key,
        defaults={"payload": payload, "next_attempt_at": timezone.now()},
    )
    return created


def _deliver(item: Outbox) -> None:
    if item.channel is None:
        send_email(
            subject=item.payload.get("subject", "Status update"),
            message=item.payload.get("message", json.dumps(item.payload, default=str)),
            recipients=[item.recipient],
        )
        return

    channel = item.channel
    if channel.type == "email":
        recipients = parse_email_recipients(channel.target)
        if not recipients:
            raise ValueError("Email channel has no valid recipients.")
        send_email(
            subject=item.payload.get("subject", "Probe notification"),
            message=item.payload.get("message", json.dumps(item.payload, default=str)),
            recipients=recipients,
        )
        return

    body = json.dumps(item.payload, default=str)
    headers = {
        "Content-Type": "application/json",
        "X-Axolotl-Event": item.event_type,
        "X-Axolotl-Timestamp": str(int(time.time())),
    }
    if channel.secret:
        signature = hmac.new(channel.secret.encode(), body.encode(), hashlib.sha256).hexdigest()
        headers["X-Axolotl-Signature"] = f"sha256={signature}"
    response = httpx.post(channel.target, content=body, headers=headers, timeout=10)
    response.raise_for_status()


def dispatch_outbox(now=None, limit: int = 20) -> int:
    """Claim due rows, deliver them and schedule retries with backoff."""
    now = now or timezone.now()
    items = list(
        Outbox.objects.filter(
            status__in=[Outbox.Status.PENDING, Outbox.Status.FAILED],
            next_attempt_at__lte=now,
        ).order_by("next_attempt_at")[:limit]
    )
    delivered = 0
    for item in items:
        claimed = Outbox.objects.filter(
            pk=item.pk,
            status__in=[Outbox.Status.PENDING, Outbox.Status.FAILED],
        ).update(status=Outbox.Status.SENDING, attempts=F("attempts") + 1)
        if not claimed:
            continue
        item.refresh_from_db()
        try:
            _deliver(item)
        except Exception as exc:
            logger.warning("Notification %s failed: %s", item.pk, exc)
            item.last_error = str(exc)[:2000]
            if item.attempts >= MAX_ATTEMPTS:
                item.status = Outbox.Status.DEAD
            else:
                item.status = Outbox.Status.FAILED
                index = min(item.attempts - 1, len(BACKOFF) - 1)
                item.next_attempt_at = now + BACKOFF[index]
            item.save(update_fields=["status", "last_error", "next_attempt_at"])
        else:
            item.status = Outbox.Status.SENT
            item.sent_at = now
            item.last_error = ""
            item.save(update_fields=["status", "sent_at", "last_error"])
            delivered += 1
    return delivered
