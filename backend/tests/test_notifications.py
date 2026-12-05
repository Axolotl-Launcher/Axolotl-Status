"""Notification enqueue and dispatch tests."""

import json

import pytest
from django.core import mail
from django.test import override_settings
from django.utils import timezone

from apps.notifications.models import Channel, ChannelProbe, Outbox
from apps.probes.enums import ProbeType
from apps.probes.models import Probe
from engine.notifications import dispatch_outbox, enqueue_episode_event
from engine.persist import record_beat
from engine.state_machine import BeatOutcome

pytestmark = pytest.mark.django_db(transaction=True)


def make_probe(name="notify-probe"):
    return Probe.objects.create(
        name=name,
        type=ProbeType.HTTP,
        interval=60,
        confirmation_k=1,
        options={"url": "https://notify.test"},
    )


def test_episode_open_enqueues_and_dispatches_webhook(webhook_sink):
    url, received = webhook_sink
    probe = make_probe()
    channel = Channel.objects.create(name="hook", type="webhook", target=url, secret="s3cret")
    ChannelProbe.objects.create(channel=channel, probe=probe, on_open=True)
    before = len(received)

    record_beat(
        probe.id,
        BeatOutcome(
            checked_at=timezone.now().replace(microsecond=0),
            ok=False,
            error_class="timeout",
        ),
        msg="down",
    )

    outbox = Outbox.objects.get(event_type="episode.opened")
    assert outbox.status == "pending"

    delivered = dispatch_outbox()

    assert delivered == 1
    outbox.refresh_from_db()
    assert outbox.status == "sent"
    assert len(received) == before + 1
    headers = received[-1]["headers"]
    assert headers["X-Axolotl-Event"] == "episode.opened"
    assert headers["X-Axolotl-Signature"].startswith("sha256=")
    body = json.loads(received[-1]["body"])
    assert body["probe"]["name"] == probe.name


def test_enqueue_is_idempotent():
    probe = make_probe("dedupe-probe")
    channel = Channel.objects.create(name="hook", type="webhook", target="https://x.test")
    ChannelProbe.objects.create(channel=channel, probe=probe)
    occurred_at = timezone.now().replace(microsecond=0)

    first = enqueue_episode_event(
        probe_id=probe.id,
        probe_name=probe.name,
        event_type="episode.opened",
        episode_id=1,
        occurred_at=occurred_at,
        cause_error_class="timeout",
    )
    second = enqueue_episode_event(
        probe_id=probe.id,
        probe_name=probe.name,
        event_type="episode.opened",
        episode_id=1,
        occurred_at=occurred_at,
        cause_error_class="timeout",
    )

    assert first == 1
    assert second == 0
    assert Outbox.objects.count() == 1


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
def test_email_channel_dispatch():
    channel = Channel.objects.create(name="mail", type="email", target="ops@example.test")
    Outbox.objects.create(
        channel=channel,
        event_type="episode.opened",
        dedupe_key="1",
        payload={"subject": "Probe down", "message": "Orders API is down."},
    )

    assert dispatch_outbox() == 1

    assert len(mail.outbox) == 1
    assert mail.outbox[0].to == ["ops@example.test"]
    assert "Orders API" in mail.outbox[0].body
