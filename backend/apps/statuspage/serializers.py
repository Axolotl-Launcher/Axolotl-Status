"""Status page serializers."""

from django.utils import timezone
from rest_framework import serializers

from apps.probes.models import Probe
from engine.statuspage import derive_component_status

from .enums import PUBLIC_STATUS_CHOICES
from .models import Component, ComponentStatusHistory, Page, Subscriber


class PageSerializer(serializers.ModelSerializer):
    class Meta:
        model = Page
        fields = (
            "id",
            "slug",
            "name",
            "description",
            "visibility",
            "custom_domain",
            "timezone",
            "footer_text",
            "show_unconfirmed",
            "allow_subscriptions",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")


class ComponentSerializer(serializers.ModelSerializer):
    probes = serializers.PrimaryKeyRelatedField(
        queryset=Probe.objects.all(), many=True, required=False
    )
    status = serializers.SerializerMethodField()

    class Meta:
        model = Component
        fields = (
            "id",
            "page",
            "group",
            "name",
            "description",
            "order",
            "manual_override",
            "manual_status",
            "manual_status_until",
            "show_uptime",
            "probes",
            "status",
        )
        read_only_fields = ("id", "status")

    def get_status(self, obj) -> str:
        return str(derive_component_status(obj, timezone.now())[0])


class ComponentStatusHistorySerializer(serializers.ModelSerializer):
    class Meta:
        model = ComponentStatusHistory
        fields = (
            "id",
            "status",
            "source",
            "episode_id",
            "started_at",
            "ended_at",
            "note",
        )
        read_only_fields = fields


class SubscriberSerializer(serializers.ModelSerializer):
    class Meta:
        model = Subscriber
        fields = (
            "id",
            "email",
            "confirmed_at",
            "unsubscribed_at",
            "bounce_count",
            "created_at",
        )
        read_only_fields = fields


class AclSerializer(serializers.Serializer):
    user_ids = serializers.ListField(child=serializers.IntegerField(), allow_empty=True)


class ProbeIdsSerializer(serializers.Serializer):
    probe_ids = serializers.ListField(child=serializers.IntegerField(), allow_empty=True)


class ManualComponentStatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=[value for value, _label in PUBLIC_STATUS_CHOICES])
    note = serializers.CharField(required=False, allow_blank=True, default="", max_length=255)
    until = serializers.DateTimeField(required=False, allow_null=True)


class SubscribeSerializer(serializers.Serializer):
    email = serializers.EmailField()
