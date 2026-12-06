"""Notification channel and outbox serializers."""

from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import EmailValidator
from rest_framework import serializers

from engine.mail import parse_email_recipients

from .models import Channel, ChannelProbe, Outbox

_validate_email = EmailValidator()


class ChannelSerializer(serializers.ModelSerializer):
    secret = serializers.CharField(write_only=True, required=False, allow_blank=True, default="")
    has_secret = serializers.SerializerMethodField()

    class Meta:
        model = Channel
        fields = (
            "id",
            "name",
            "type",
            "target",
            "secret",
            "has_secret",
            "enabled",
            "created_at",
        )
        read_only_fields = ("id", "has_secret", "created_at")

    def get_has_secret(self, obj) -> bool:
        return bool(obj.secret)

    def validate(self, attrs):
        channel_type = attrs.get("type", getattr(self.instance, "type", None))
        if channel_type == Channel.Type.EMAIL and "target" in attrs:
            recipients = parse_email_recipients(attrs["target"])
            if not recipients:
                raise serializers.ValidationError(
                    {"target": ["At least one email address is required."]}
                )
            invalid = []
            for addr in recipients:
                try:
                    _validate_email(addr)
                except DjangoValidationError:
                    invalid.append(addr)
            if invalid:
                raise serializers.ValidationError(
                    {"target": [f"Invalid email address(es): {', '.join(invalid)}"]}
                )
            attrs["target"] = ", ".join(recipients)
        return attrs


class ChannelProbeSerializer(serializers.ModelSerializer):
    probe_name = serializers.CharField(source="probe.name", read_only=True)

    class Meta:
        model = ChannelProbe
        fields = ("id", "probe", "probe_name", "on_open", "on_close", "on_flapping")
        read_only_fields = ("id", "probe_name")


class ChannelProbeWriteSerializer(serializers.Serializer):
    probe_id = serializers.IntegerField()
    on_open = serializers.BooleanField(required=False, default=True)
    on_close = serializers.BooleanField(required=False, default=True)
    on_flapping = serializers.BooleanField(required=False, default=False)


class OutboxSerializer(serializers.ModelSerializer):
    channel_name = serializers.CharField(source="channel.name", read_only=True)

    class Meta:
        model = Outbox
        fields = (
            "id",
            "channel",
            "channel_name",
            "recipient",
            "event_type",
            "dedupe_key",
            "payload",
            "status",
            "attempts",
            "next_attempt_at",
            "last_error",
            "created_at",
            "sent_at",
        )
        read_only_fields = fields
