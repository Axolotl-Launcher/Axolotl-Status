"""Admin serializers: retention settings, users, cleanup logs and audit."""

from django.contrib.auth import get_user_model
from rest_framework import serializers

from apps.accounts.models import AuditLog, Role
from apps.heartbeats.models import CleanupLog, RetentionConfig

User = get_user_model()


class RetentionConfigSerializer(serializers.ModelSerializer):
    class Meta:
        model = RetentionConfig
        fields = (
            "heartbeat_days",
            "rollup_minute_days",
            "rollup_hour_days",
            "rollup_day_days",
            "artifact_days",
            "updated_at",
        )
        read_only_fields = ("updated_at",)


class CleanupLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = CleanupLog
        fields = (
            "id",
            "kind",
            "status",
            "started_at",
            "finished_at",
            "duration_ms",
            "range_from",
            "range_to",
            "rows_affected",
            "partitions_dropped",
            "partitions_skipped",
            "error",
            "triggered_by",
        )
        read_only_fields = fields


class AdminUserSerializer(serializers.ModelSerializer):
    role = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ("id", "username", "email", "is_active", "role", "last_login")
        read_only_fields = fields

    def get_role(self, obj) -> str:
        profile = getattr(obj, "profile", None)
        return profile.role if profile else Role.VIEWER


class AdminUserCreateSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=150)
    email = serializers.EmailField(required=False, allow_blank=True, default="")
    password = serializers.CharField(min_length=12, trim_whitespace=False)
    role = serializers.ChoiceField(choices=Role.choices, default=Role.VIEWER)


class AdminUserUpdateSerializer(serializers.Serializer):
    role = serializers.ChoiceField(choices=Role.choices, required=False)
    is_active = serializers.BooleanField(required=False)


class AuditLogSerializer(serializers.ModelSerializer):
    actor_username = serializers.CharField(source="actor.username", read_only=True)

    class Meta:
        model = AuditLog
        fields = (
            "id",
            "actor",
            "actor_username",
            "action",
            "target_type",
            "target_id",
            "detail",
            "created_at",
        )
        read_only_fields = fields


class RetentionConfigUpdateSerializer(serializers.Serializer):
    heartbeat_days = serializers.IntegerField(min_value=1, max_value=3650, required=False)
    rollup_minute_days = serializers.IntegerField(min_value=1, max_value=30, required=False)
    rollup_hour_days = serializers.IntegerField(min_value=1, max_value=730, required=False)
    rollup_day_days = serializers.IntegerField(min_value=1, max_value=3650, required=False)
    artifact_days = serializers.IntegerField(min_value=1, max_value=3650, required=False)
