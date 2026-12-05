"""Notification channel and outbox serializers."""

from rest_framework import serializers

from .models import Channel, ChannelProbe, Outbox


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
